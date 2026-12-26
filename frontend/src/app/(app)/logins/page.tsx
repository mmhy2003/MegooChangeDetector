import { Lock, Plus } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { loginState, SignInLink } from "@/components/login-state";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { getTimezone, requireSignedIn, serverApi } from "@/lib/server-api";
import type { Login } from "@/lib/types";

export const metadata: Metadata = { title: "Logins" };

export default async function LoginsPage() {
  await requireSignedIn();
  const [timezone, found] = await Promise.all([getTimezone(), serverApi<Login[]>("/api/logins")]);
  const logins = (found ?? []).toSorted((a, b) => Number(b.state === "signed_out") - Number(a.state === "signed_out"));
  if (logins.length === 0) {
    return (
      <>
        <PageHeader title="Logins" />
        <EmptyState
          icon={Lock}
          title="No saved logins"
          action={
            <Button asChild>
              <Link href="/logins/new">Add a login</Link>
            </Button>
          }
        >
          Sign in to a site once, and your watches can use it.
        </EmptyState>
      </>
    );
  }
  return (
    <>
      <PageHeader title="Logins">
        <Button asChild variant="ghost" className="-my-1 max-lg:size-11 max-lg:px-0">
          <Link href="/logins/new" aria-label="Add a login">
            <Plus className="size-5" aria-hidden="true" />
            <span className="max-lg:hidden">Add a login</span>
          </Link>
        </Button>
      </PageHeader>
      <ul className="grid gap-2 px-4 pb-8 sm:px-6 lg:grid-cols-2">
        {logins.map((login) => (
          <li key={login.id} className="grid min-w-0 content-start rounded-xl border bg-card">
            <Link
              href={`/logins/${login.id}`}
              className="grid min-w-0 gap-0.5 rounded-xl px-3 py-2.5 outline-offset-2 hover:bg-accent focus-visible:outline-2"
            >
              <span className="line-clamp-2 font-semibold wrap-anywhere">{login.name}</span>
              <span className="truncate text-sm text-muted-foreground">{URL.parse(login.sign_in_url)?.host}</span>
              <span className={login.state === "signed_out" ? "text-sm font-medium text-attention" : "text-sm text-muted-foreground"}>
                {loginState(login, timezone)}
              </span>
            </Link>
            {login.state === "signed_out" && (
              <div className="grid px-3 pt-1 pb-3">
                <SignInLink login={login.id} back="/logins" />
              </div>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
