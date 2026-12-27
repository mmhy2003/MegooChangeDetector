import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { DeleteLogin } from "@/app/(app)/logins/[id]/delete-login";
import { EditLogin } from "@/app/(app)/logins/[id]/edit-login";
import { WhenItExpires } from "@/app/(app)/logins/[id]/when-it-expires";
import { loginState, SignInLink } from "@/components/login-state";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { getTimezone, requireSignedIn, serverApiOnce, titleOf } from "@/lib/server-api";
import type { Login } from "@/lib/types";

export async function generateMetadata({ params }: PageProps<"/logins/[id]">): Promise<Metadata> {
  return titleOf<Login>(`/api/logins/${encodeURIComponent((await params).id)}`, ({ name }) => name, "Login");
}

export default async function LoginPage({ params }: PageProps<"/logins/[id]">) {
  await requireSignedIn();
  const id = encodeURIComponent((await params).id);
  const [timezone, login] = await Promise.all([getTimezone(), serverApiOnce<Login>(`/api/logins/${id}`)]);
  if (!login) notFound();
  const waiting = login.watches.length;
  return (
    <>
      <PageHeader title={login.name} back="/logins" />
      <div className="grid max-w-md gap-6 px-4 pb-8 sm:px-6">
        {login.state === "ready" ? (
          <div className="grid gap-3">
            <p className="font-medium">{loginState(login, timezone)}</p>
            <Button asChild variant="outline">
              <Link href={`/logins/${login.id}/sign-in`} prefetch={false}>
                Sign in again
              </Link>
            </Button>
          </div>
        ) : (
          <div className="grid gap-1 rounded-xl bg-attention-surface p-3 text-attention-surface-foreground">
            <p className="font-semibold">{loginState(login, timezone)}</p>
            {login.automatic_message && <p className="text-sm">Signing in for you didn&apos;t work. {login.automatic_message}</p>}
            {waiting > 0 && <p className="text-sm">Its watches wait until you sign in.</p>}
            <div className="mt-2 grid">
              <SignInLink login={login.id} back={`/logins/${login.id}`} />
            </div>
          </div>
        )}

        <section className="grid gap-2">
          <h2 className="font-semibold">Watches</h2>
          {waiting ? (
            <ul className="divide-y rounded-lg border bg-card">
              {login.watches.map((watch) => (
                <li key={watch.id}>
                  <Link
                    href={`/watches/${watch.id}`}
                    className="grid min-h-11 content-center px-3 py-2 wrap-anywhere outline-offset-[-2px] hover:bg-accent focus-visible:outline-2"
                  >
                    {watch.name}
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No watch uses it yet. Choose it when you add one.</p>
          )}
        </section>

        {login.state !== "new" && <WhenItExpires key={login.automatic} login={login} />}
        <EditLogin login={login} />
        <DeleteLogin login={login} />
      </div>
    </>
  );
}
