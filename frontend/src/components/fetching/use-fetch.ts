import { useCallback, useState } from "react";

import { messageOf, useAsking } from "@/components/chooser/use-preview";
import { api, ApiError } from "@/lib/api";
import { toSend, type EditedRequest } from "@/lib/request";
import type { Fetched } from "@/lib/types";

/** What went wrong. `said`: the start of what the API answered. */
export type FetchProblem = { code: string; message: string; said: string; isPage: boolean };

/** Has an answer fetched by the checker, so that values in it can be chosen. */
export function useFetch(onReady: (fetched: Fetched) => void, onProblem: (code: string) => void) {
  const [id, setId] = useState<string>();
  const [fetched, setFetched] = useState<Fetched>();
  const [problem, setProblem] = useState<FetchProblem>();

  /** `watch` is where the values are that the app has already. */
  const load = useCallback(async (url: string, request: EditedRequest, watch?: string) => {
    setProblem(undefined);
    try {
      setId((await api<{ id: string }>("/api/fetches", { method: "POST", body: { url, request: toSend(request), watch_id: watch } })).id);
    } catch (error) {
      const code = error instanceof ApiError ? error.code : "";
      setProblem({ code, message: messageOf(error), said: "", isPage: false });
      onProblem(code);
    }
  }, [onProblem]);

  useAsking<Fetched>(
    "fetches",
    id,
    (answer) => answer.state !== "working",
    (answer) => {
      setId(undefined);
      if (answer.state === "ready") {
        setFetched(answer);
        onReady(answer);
        return;
      }
      const { code, title, advice } = answer.problem!;
      setProblem({ code, message: `${title}. ${advice}`, said: answer.excerpt, isPage: answer.is_page });
      onProblem(code);
    },
  );
  return { fetched, loading: id !== undefined, problem, load };
}
