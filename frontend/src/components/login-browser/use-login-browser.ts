import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError } from "@/lib/api";
import { leaveFor } from "@/lib/leave";

const TAKEN_OVER = 4001;
const SIGNED_OUT = 4002;
const TRY_AGAIN_AFTER = 1000;
const SLOW_AFTER = 30_000;

export type Option = { value: string; label: string; chosen: boolean; disabled: boolean };
export type Question = { text: string; can_cancel: boolean };

/** What the checker says. See backend/app/logins/browser.py */
type Message =
  | { t: "page"; url: string }
  | { t: "focus"; editable: boolean; secret: boolean; tapped: boolean }
  | { t: "options"; options: Option[] }
  | ({ t: "question" } & Question)
  | { t: "problem"; title: string; advice: string }
  | { t: "saving" }
  | { t: "passing"; busy: boolean } // Cloudflare's check
  | { t: "saved"; watches: number }
  | { t: "not_saved" | "closed"; code: string; message: string };

export type Phase =
  | { name: "opening" | "open" | "saving" }
  | { name: "saved"; watches: number }
  | { name: "another"; message: string } // the login browser of another login is open
  | { name: "ended"; message: string };

/** `tapped`: it's the answer to a tap. Otherwise the site has moved the focus by itself. */
type Listeners = { onFocus: (editable: boolean, secret: boolean, tapped: boolean) => void };

/** The connection to the browser that the checker runs. It survives a phone that is locked for a while. */
export function useLoginBrowser(login: string, { onFocus }: Listeners) {
  const socket = useRef<WebSocket>(undefined);
  const size = useRef<{ w: number; h: number }>(undefined);
  const over = useRef(false);
  const focus = useRef(onFocus);
  useEffect(() => void (focus.current = onFocus));

  const [phase, setPhase] = useState<Phase>({ name: "opening" });
  const [picture, setPicture] = useState<string>();
  const [url, setUrl] = useState("");
  const [options, setOptions] = useState<Option[]>();
  const [question, setQuestion] = useState<Question>();
  const [notice, setNotice] = useState<string>();
  const [slow, setSlow] = useState(false);
  const [passing, setPassing] = useState(false);
  const [attempt, setAttempt] = useState({ number: 0, instead: false });

  const send = useCallback((message: object) => {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(message));
  }, []);

  const end = useCallback((next: Phase) => {
    over.current = true;
    setPhase(next);
  }, []);

  const receive = useCallback(
    (message: Message) => {
      if (message.t === "page") setUrl(message.url);
      else if (message.t === "focus") focus.current(message.editable, message.secret, message.tapped);
      else if (message.t === "options") setOptions(message.options);
      else if (message.t === "question") setQuestion(message);
      else if (message.t === "problem") setNotice(`${message.title}. ${message.advice}`);
      else if (message.t === "passing") setPassing(message.busy);
      else if (message.t === "saving") setPhase({ name: "saving" });
      else if (message.t === "saved") end({ name: "saved", watches: message.watches });
      else if (message.t === "closed") end({ name: "ended", message: message.message });
      else if (message.t === "not_saved") {
        setPhase({ name: "open" });
        setNotice(message.message);
      }
    },
    [end],
  );

  useEffect(() => {
    let gone = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let instead = attempt.instead;
    let newest = 0; // of all tries to connect, only the newest one counts
    over.current = false;

    async function connect() {
      clearTimeout(retry);
      if (gone || over.current) return;
      const mine = ++newest;
      const isOld = () => gone || over.current || mine !== newest;
      try {
        // Opens it, or finds the one that's still open.
        await api(`/api/logins/${login}/browser`, { method: "POST", body: { instead } });
        instead = false;
      } catch (problem) {
        if (isOld()) return;
        if (problem instanceof ApiError && problem.code === "another_open") end({ name: "another", message: problem.message });
        else if (problem instanceof ApiError && problem.status === 404) end({ name: "ended", message: problem.message });
        else retry = setTimeout(connect, TRY_AGAIN_AFTER * 3);
        return;
      }
      if (isOld()) return;
      const { protocol, host } = window.location;
      const connection = new WebSocket(`${protocol === "https:" ? "wss" : "ws"}://${host}/api/logins/${login}/browser`);
      socket.current = connection;
      connection.binaryType = "blob";
      connection.onopen = () => size.current && send({ t: "size", ...size.current });
      connection.onmessage = ({ data }) => {
        if (data instanceof Blob) {
          setPhase((phase) => (phase.name === "opening" ? { name: "open" } : phase));
          setPicture(URL.createObjectURL(data));
        } else receive(JSON.parse(data));
      };
      connection.onclose = ({ code }) => {
        if (isOld()) return;
        if (code === TAKEN_OVER) end({ name: "ended", message: "This sign-in is open in another window." });
        else if (code === SIGNED_OUT) leaveFor(`/sign-in?next=${encodeURIComponent(window.location.pathname)}`);
        else retry = setTimeout(connect, TRY_AGAIN_AFTER);
      };
    }

    // Phones drop the connection when the screen is locked, and don't always say so.
    const wakeUp = () => {
      if (!document.hidden && socket.current && socket.current.readyState > WebSocket.OPEN) void connect();
    };
    document.addEventListener("visibilitychange", wakeUp);
    void connect();
    const patience = setTimeout(() => setSlow(true), SLOW_AFTER);
    return () => {
      gone = true;
      clearTimeout(patience);
      clearTimeout(retry);
      document.removeEventListener("visibilitychange", wakeUp);
      socket.current?.close();
    };
  }, [login, attempt, send, receive, end]);

  // Leaving the screen another way, such as with the phone's own back button.
  useEffect(
    () => () => {
      if (!over.current) void api(`/api/logins/${login}/browser`, { method: "DELETE" }).catch(() => {});
    },
    [login],
  );

  useEffect(() => {
    if (!("megooTesting" in window)) return;
    Object.assign(window, { megooDropConnection: () => socket.current?.close() });
  }, []);

  return {
    phase,
    picture,
    url,
    options,
    question,
    notice,
    slow, // it takes longer than usual
    passing, // Cloudflare's check
    send,
    resize: useCallback(
      (w: number, h: number) => {
        if (size.current?.w === w && size.current.h === h) return;
        size.current = { w, h };
        send({ t: "size", w, h });
      },
      [send],
    ),
    /** The picture is on the screen: the next one can come. */
    seen: useCallback(
      (shown: string) => {
        URL.revokeObjectURL(shown);
        send({ t: "seen" });
      },
      [send],
    ),
    choose: (value?: string) => {
      setOptions(undefined);
      if (value !== undefined) send({ t: "select", value });
    },
    answer: (ok: boolean) => {
      setQuestion(undefined);
      send({ t: "answer", ok });
    },
    save: () => {
      setNotice(undefined);
      setPhase({ name: "saving" });
      send({ t: "save" });
    },
    startAgain: (instead = false) => {
      setPhase({ name: "opening" });
      setNotice(undefined);
      setSlow(false);
      setPassing(false);
      setAttempt(({ number }) => ({ number: number + 1, instead }));
    },
    close: useCallback(() => {
      over.current = true;
      return api(`/api/logins/${login}/browser`, { method: "DELETE" }).catch(() => {}); // it closes by itself later
    }, [login]),
  };
}
