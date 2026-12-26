import { api } from "@/lib/api";

export type News = { kind: "watch" | "change" | "preview" | "telegram" | "everything"; id: string | null };

const listeners = new Set<(news: News) => void>();
let source: EventSource | undefined;
let retry: ReturnType<typeof setTimeout> | undefined;

/** Calls back when something is new. All parts of the page share one connection. */
export function listenForNews(listener: (news: News) => void): () => void {
  listeners.add(listener);
  if (!source) connect();
  return () => {
    listeners.delete(listener);
    if (listeners.size > 0) return;
    clearTimeout(retry);
    source?.close();
    source = undefined;
  };
}

function connect(isAgain = false) {
  source = new EventSource("/api/events");
  // While there was no connection, anything can have happened.
  source.onopen = () => isAgain && pass({ kind: "everything", id: null });
  source.onmessage = (event) => pass(JSON.parse(event.data));
  source.onerror = () => {
    isAgain = true;
    // Browsers try again by themselves, unless the answer was an error.
    if (source?.readyState !== EventSource.CLOSED) return;
    retry = setTimeout(tryAgain, 5000);
  };
}

async function tryAgain() {
  // Not signed in any more? Then the next thing the user does leads to sign-in. This must not do it
  // by itself, because the user may be on the way to somewhere else.
  const status = await api<{ state: string }>("/api/account/status").catch(() => undefined);
  if (listeners.size > 0 && status?.state !== "signed_out") connect(true);
}

function pass(news: News) {
  for (const listener of listeners) listener(news);
}
