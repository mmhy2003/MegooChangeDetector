import Link from "next/link";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { when } from "@/lib/dates";
import type { Login } from "@/lib/types";

export function loginState(login: Pick<Login, "state" | "signed_out_since">, timezone: string): string {
  if (login.state === "ready") return "Signed in";
  if (login.state === "new" || !login.signed_out_since) return "Not signed in yet";
  return `Signed out since ${when(login.signed_out_since, timezone).replace(/^(at|on) /, "")}`;
}

/** Leads to the login browser, and then back to here. */
export function SignInLink({ login, back, children = "Sign in" }: { login: string; back: string; children?: ReactNode }) {
  return (
    <Button asChild variant="destructive">
      <Link href={`/logins/${login}/sign-in?back=${encodeURIComponent(back)}`} prefetch={false}>
        {children}
      </Link>
    </Button>
  );
}
