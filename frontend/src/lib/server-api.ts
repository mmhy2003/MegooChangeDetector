import "server-only";

import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import { NOT_ANSWERING } from "@/lib/not-answering";
import type { Clock } from "@/lib/types";

export type AccountState = "setup" | "signed_out" | "signed_in";

const API = process.env.API_URL ?? "http://api:8000";

/** Calls the API from the server, as the visitor. Null means that it isn't there, or signed out. */
export async function serverApi<T>(path: string): Promise<T | null> {
  const cookie = (await cookies()).toString();
  let response: Response;
  try {
    response = await fetch(API + path, { headers: { cookie }, cache: "no-store", signal: AbortSignal.timeout(5000) });
  } catch (cause) {
    throw notAnswering(cause);
  }
  if ([401, 404, 422].includes(response.status)) return null; // 422: not even a possible address
  if (!response.ok) throw notAnswering(response.status);
  return response.json();
}

export const accountState = cache(async (): Promise<AccountState> => {
  const status = await serverApi<{ state: AccountState }>("/api/account/status");
  return status!.state;
});

/** The same answer for a page and its title, without asking twice. */
export const serverApiOnce = cache(serverApi) as typeof serverApi;

/** For the title of the browser's tab: what's open, or else what kind of page it is. */
export async function titleOf<T>(path: string, name: (found: T) => string, otherwise: string): Promise<{ title: string }> {
  const found = await serverApiOnce<T>(path).catch(() => null); // the page itself says what's wrong
  return { title: found ? name(found) : otherwise };
}

/** How to write times. */
export async function getClock(): Promise<Clock> {
  const account = await serverApi<Clock>("/api/account");
  // Only these two, because it's passed on to the browser.
  return { timezone: account?.timezone ?? "UTC", time_format: account?.time_format ?? "24h" };
}

/**
 * Every page that needs an account starts with this. A check in the layout isn't enough, because
 * Next.js doesn't run the layout again when you move between pages. pages.test.ts looks for it.
 */
export async function requireSignedIn(): Promise<void> {
  const state = await accountState();
  if (state === "setup") redirect("/setup");
  if (state === "signed_out") {
    const page = (await headers()).get("x-page") ?? "/"; // set in proxy.ts
    redirect(`/sign-in?next=${encodeURIComponent(page)}`);
  }
}

function notAnswering(cause: unknown) {
  return Object.assign(new Error("The API isn't answering", { cause }), { digest: NOT_ANSWERING });
}
