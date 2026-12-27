import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError } from "@/lib/api";
import { listenForNews } from "@/lib/news";
import type { Preview, Suggestion } from "@/lib/types";

const ASK_EVERY = 3000; // in case the news doesn't arrive

/** What AI is asked to find. `find` is an area that isn't on the page any more. */
export type Wanted = { wish: string; find?: { name: string; text: string }; ai_model_id: string | null };

const messageOf = (problem: unknown) => (problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");

/** Asks for the preview until `isDone`, whenever there may be something new about it. */
function useAsking(id: string | undefined, isDone: (preview: Preview) => boolean, onDone: (preview: Preview) => void) {
  const latest = useRef({ isDone, onDone });
  useEffect(() => void (latest.current = { isDone, onDone }));
  useEffect(() => {
    if (!id) return;
    let over = false;
    const ask = async () => {
      const answer = await api<Preview>(`/api/previews/${id}`).catch(() => undefined);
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
  }, [id]);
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
  const load = useCallback(async (url: string, login: string | null = null, what?: Wanted) => {
    setError(undefined);
    setNeedsLogin(false);
    setSearching(undefined);
    wanted.current = what;
    try {
      setId((await api<{ id: string }>("/api/previews", { method: "POST", body: { url, login_id: login } })).id);
    } catch (problem) {
      setError(messageOf(problem));
    }
  }, []);

  useAsking(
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
  useAsking(
    searching,
    (answer) => answer.suggestion !== null && answer.suggestion.state !== "working",
    (answer) => {
      setSearching(undefined);
      onSuggestion(answer.suggestion!);
    },
  );

  return { preview, loading: id !== undefined, error, needsLogin, load, suggest, searching: searching !== undefined };
}
