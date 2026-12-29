import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError } from "@/lib/api";
import { listenForNews } from "@/lib/news";
import type { Preview, Step, Suggestion } from "@/lib/types";

const ASK_EVERY = 3000; // in case the news doesn't arrive
const ASK_OPEN_EVERY = 15_000; // the same, while nothing is being done

/** What the user does on a page that stays open. As Action in backend/app/pages/routes.py. */
export type Action =
  | { do: "tap"; x: number; y: number }
  | { do: "hide"; selector: string }
  | { do: "scroll" }
  | { do: "remove"; index: number }
  | { do: "answer"; yes: boolean; number: number };

/** The page while it stays open, so that the user can get it ready. */
export type LivePage = {
  busy: boolean;
  error?: string;
  open: () => void;
  close: () => void;
  act: (action: Action) => void;
  setNeeded: (index: number, needed: boolean) => void;
};

/** What AI is asked to find. `find` is an area that isn't on the page any more. */
export type Wanted = { wish: string; find?: { name: string; text: string }; ai_model_id: string | null };

export const messageOf = (problem: unknown) => (problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");

/** Asks for it until `isDone`, whenever there may be something new about it. */
export function useAsking<T>(what: "previews" | "fetches", id: string | undefined, isDone: (answer: T) => boolean, onDone: (answer: T) => void) {
  const latest = useRef({ isDone, onDone });
  useEffect(() => void (latest.current = { isDone, onDone }));
  useEffect(() => {
    if (!id) return;
    let over = false;
    const ask = async () => {
      const answer = await api<T>(`/api/${what}/${id}`).catch(() => undefined);
      if (over || !answer || !latest.current.isDone(answer)) return;
      over = true;
      latest.current.onDone(answer);
    };
    const stop = listenForNews((news) => (news.id === id || news.kind === "everything") && void ask());
    const timer = setInterval(ask, ASK_EVERY);
    return () => {
      over = true;
      stop();
      clearInterval(timer);
    };
  }, [what, id]);
}

/** Has a page opened by the checker, so that parts of it can be picked, by hand or by AI. */
export function usePreview(onSuggestion: (suggestion: Suggestion) => void, onReady: (preview: Preview) => void) {
  const [id, setId] = useState<string>();
  const [preview, setPreview] = useState<Preview>();
  const [error, setError] = useState<string>();
  const [needsLogin, setNeedsLogin] = useState(false);
  const [searching, setSearching] = useState<string>(); // the preview in which AI is looking
  const wanted = useRef<Wanted>(undefined);

  const suggest = useCallback(
    async (preview: string, what: Wanted) => {
      setSearching(undefined);
      try {
        await api(`/api/previews/${preview}/suggest`, { method: "POST", body: what });
        setSearching(preview);
      } catch (problem) {
        onSuggestion({ state: "failed", areas: [], message: messageOf(problem) });
      }
    },
    [onSuggestion],
  );

  /** With `what`, AI looks for it as soon as the page is there. */
  const load = useCallback(async (url: string, login: string | null = null, steps: Step[] = [], what?: Wanted) => {
    setError(undefined);
    setNeedsLogin(false);
    setSearching(undefined);
    wanted.current = what;
    try {
      setId((await api<{ id: string }>("/api/previews", { method: "POST", body: { url, login_id: login, steps } })).id);
    } catch (problem) {
      setError(messageOf(problem));
    }
  }, []);

  useAsking<Preview>(
    "previews",
    id,
    (answer) => answer.state !== "working",
    (answer) => {
      setId(undefined);
      setNeedsLogin(answer.needs_login);
      if (answer.state !== "ready") {
        setError(`${answer.problem?.title}. ${answer.problem?.advice}`);
        return;
      }
      setPreview(answer);
      if (wanted.current) void suggest(answer.id, wanted.current);
      onReady(answer);
    },
  );
  useAsking<Preview>(
    "previews",
    searching,
    (answer) => answer.suggestion !== null && answer.suggestion.state !== "working",
    (answer) => {
      setSearching(undefined);
      onSuggestion(answer.suggestion!);
    },
  );

  const live = useLivePage(preview, setPreview);
  return { preview, loading: id !== undefined, error, needsLogin, load, suggest, searching: searching !== undefined, live };
}

function useLivePage(preview: Preview | undefined, setPreview: (preview: Preview) => void): LivePage {
  const [asking, setAsking] = useState(false); // sent, and not in what we've got yet
  const [error, setError] = useState<string>();
  const id = preview?.id;
  const isOpen = preview !== undefined && preview.live !== null;
  const busy = asking || preview?.busy === true || preview?.live === "opening";

  const newest = useRef(0); // of all questions, only the answer to the newest one counts
  const refresh = useCallback(async () => {
    if (!id) return;
    const mine = ++newest.current;
    const answer = await api<Preview>(`/api/previews/${id}`).catch(() => undefined);
    if (!answer || mine !== newest.current) return;
    setPreview(answer);
    setAsking(false);
  }, [id, setPreview]);

  useEffect(() => {
    if (!id) return;
    // Also while it isn't open: what moves by itself is only known a few seconds later.
    const stop = listenForNews((news) => (news.id === id || (isOpen && news.kind === "everything")) && void refresh());
    const timer = isOpen ? setInterval(refresh, busy ? ASK_EVERY : ASK_OPEN_EVERY) : undefined;
    return () => {
      stop();
      clearInterval(timer);
    };
  }, [id, isOpen, busy, refresh]);

  const send = useCallback(
    async (path: string, method: "POST" | "PATCH", body?: object) => {
      newest.current++; // what's on its way is from before
      setAsking(true);
      setError(undefined);
      try {
        await api(`/api/previews/${id}${path}`, { method, body });
      } catch (problem) {
        setError(messageOf(problem));
      }
      await refresh();
    },
    [id, refresh],
  );
  return {
    busy,
    error,
    open: useCallback(() => void send("/live", "POST"), [send]),
    close: useCallback(() => {
      if (id && isOpen) void api(`/api/previews/${id}/live`, { method: "DELETE" }).then(refresh, () => {});
    }, [id, isOpen, refresh]),
    act: useCallback((action: Action) => void send("/actions", "POST", action), [send]),
    setNeeded: useCallback((index: number, needed: boolean) => void send(`/steps/${index}`, "PATCH", { needed }), [send]),
  };
}
