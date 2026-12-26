import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { PasswordForm } from "@/app/(app)/settings/password-form";
import { SignOut } from "@/app/(app)/settings/sign-out";
import { TimezoneChoice } from "@/app/(app)/settings/timezone-choice";
import { PageHeader } from "@/components/page-header";
import { ThemeChoice } from "@/components/theme-choice";
import { requireSignedIn, serverApi } from "@/lib/server-api";

export const metadata: Metadata = { title: "Settings" };

export default async function SettingsPage() {
  await requireSignedIn();
  const account = await serverApi<{ timezone: string }>("/api/account");
  if (!account) redirect("/sign-in?next=%2Fsettings"); // it ended just now
  // Listed here and not in the browser, whose list can differ.
  const timezones = [...new Set(["UTC", ...Intl.supportedValuesOf("timeZone"), account.timezone])].sort();
  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid max-w-md gap-8 px-4 pb-8 sm:px-6">
        <ThemeChoice />
        <TimezoneChoice current={account.timezone} timezones={timezones} />
        <PasswordForm />
        <SignOut />
      </div>
    </>
  );
}
