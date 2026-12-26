import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { SignInScreen } from "@/app/(login-browser)/logins/[id]/sign-in/sign-in-screen";
import { safeNext } from "@/lib/next-page";
import { requireSignedIn, serverApi } from "@/lib/server-api";
import type { Login } from "@/lib/types";

export const metadata: Metadata = { title: "Sign in to a site" };

/** Without the app's menu, because a phone has no room to spare. */
export default async function SignInToSitePage({ params, searchParams }: PageProps<"/logins/[id]/sign-in">) {
  await requireSignedIn();
  const { id } = await params;
  const { back } = await searchParams;
  const login = await serverApi<Login>(`/api/logins/${encodeURIComponent(id)}`);
  if (!login) notFound();
  return <SignInScreen login={{ id: login.id, name: login.name }} back={typeof back === "string" ? safeNext(back) : `/logins/${login.id}`} />;
}
