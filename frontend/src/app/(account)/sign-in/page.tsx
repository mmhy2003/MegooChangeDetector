import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { SignInForm } from "@/app/(account)/sign-in/sign-in-form";
import { safeNext } from "@/lib/next-page";
import { accountState } from "@/lib/server-api";

export const metadata: Metadata = { title: "Sign in" };

export default async function SignInPage({ searchParams }: PageProps<"/sign-in">) {
  const { next } = await searchParams;
  const goTo = safeNext(typeof next === "string" ? next : undefined);
  const state = await accountState();
  if (state === "setup") redirect("/setup");
  if (state === "signed_in") redirect(goTo);
  return (
    <>
      <h1 className="text-2xl font-bold tracking-tight">Sign in to Change Detector</h1>
      <SignInForm next={goTo} />
    </>
  );
}
