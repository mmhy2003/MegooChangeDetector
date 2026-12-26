import "server-only";

import { cookies } from "next/headers";
import { cache } from "react";

import { NOT_ANSWERING } from "@/lib/not-answering";

export type AccountState = "setup" | "signed_out" | "signed_in";

const API = process.env.API_URL ?? "http://api:8000";

/** Calls the API from the server, as the visitor. Null means signed out. */
export async function serverApi<T>(path: string): Promise<T | null> {
  const headers = { cookie: (await cookies()).toString() };
  let response: Response;
  try {
    response = await fetch(API + path, { headers, cache: "no-store", signal: AbortSignal.timeout(5000) });
  } catch (cause) {
    throw notAnswering(cause);
  }
  if (response.status === 401) return null;
  if (!response.ok) throw notAnswering(response.status);
  return response.json();
}

export const accountState = cache(async (): Promise<AccountState> => {
  const status = await serverApi<{ state: AccountState }>("/api/account/status");
  return status!.state;
});

function notAnswering(cause: unknown) {
  return Object.assign(new Error("The API isn't answering", { cause }), { digest: NOT_ANSWERING });
}
