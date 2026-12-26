import { useCallback, useEffect, useState } from "react";

import { api, ApiError } from "@/lib/api";
import { listenForNews } from "@/lib/news";
import type { Preview } from "@/lib/types";

const ASK_EVERY = 3000; // in case the news doesn't arrive

/** Has a page opened by the checker, so that parts of it can be picked. */
export function usePreview() {
  const [id, setId] = useState<string>();
  const [preview, setPreview] = useState<Preview>();
  const [error, setError] = useState<string>();
  const [needsLogin, setNeedsLogin] = useState(false);
  const loading = id !== undefined;

  const load = useCallback(async (url: string, login: string | null = null) => {
    setError(undefined);
    setNeedsLogin(false);
    try {
      setId((await api<{ id: string }>("/api/previews", { method: "POST", body: { url, login_id: login } })).id);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
    }
  }, []);

  useEffect(() => {
    if (!id) return;
    let over = false;
    const ask = async () => {
      const answer = await api<Preview>(`/api/previews/${id}`).catch(() => undefined);
      if (over || !answer || answer.state === "working") return;
      over = true;
      setId(undefined);
      setNeedsLogin(answer.needs_login);
      if (answer.state === "ready") setPreview(answer);
      else setError(`${answer.problem?.title}. ${answer.problem?.advice}`);
    };
    const stop = listenForNews((news) => (news.id === id || news.kind === "everything") && void ask());
    const timer = setInterval(ask, ASK_EVERY);
    return () => {
      over = true;
      stop();
      clearInterval(timer);
    };
  }, [id]);

  return { preview, loading, error, needsLogin, load };
}
