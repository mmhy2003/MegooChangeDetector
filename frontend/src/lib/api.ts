import { leaveFor } from "@/lib/leave";

/** `message` is written for the user and can be shown as it is. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

/** Calls the API from the browser. */
export async function api<T = void>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const { method = "GET", body } = options;
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      ...(body !== undefined && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
  } catch {
    throw new ApiError(0, "no_connection", "Can't reach the server. Check your connection and try again.");
  }
  const text = await response.text();
  if (response.ok) return (text ? JSON.parse(text) : undefined) as T;

  const error = readError(response.status, text);
  if (error.code === "signed_out") {
    const here = window.location.pathname + window.location.search;
    leaveFor(`/sign-in?next=${encodeURIComponent(here)}`);
  }
  throw error;
}

function readError(status: number, text: string): ApiError {
  try {
    const { code, message } = JSON.parse(text).detail;
    return new ApiError(status, code, message);
  } catch {
    // Not the API's own format, so the proxy answered for it.
    return new ApiError(status, "not_answering", "The server isn't answering. Try again in a moment.");
  }
}
