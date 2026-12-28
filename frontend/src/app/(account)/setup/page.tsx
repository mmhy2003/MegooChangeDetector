import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { SetupForm } from "@/app/(account)/setup/setup-form";
import { accountState } from "@/lib/server-api";

export const metadata: Metadata = { title: "Set up" };

export default async function SetupPage() {
  if ((await accountState()) !== "setup") redirect("/");
  return (
    <>
      <div className="grid gap-1.5">
        <h1 className="text-2xl font-bold tracking-tight">Welcome to Change Detector</h1>
        <p className="text-muted-foreground">Create the account for this installation.</p>
      </div>
      <SetupForm />
    </>
  );
}
