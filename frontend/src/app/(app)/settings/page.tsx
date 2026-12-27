import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { Ai } from "@/app/(app)/settings/ai/ai";
import { Alerts } from "@/app/(app)/settings/alerts/alerts";
import { Cloudflare } from "@/app/(app)/settings/cloudflare";
import { PasswordForm } from "@/app/(app)/settings/password-form";
import { PreferenceChoice } from "@/app/(app)/settings/preference-choice";
import { SignOut } from "@/app/(app)/settings/sign-out";
import { PageHeader } from "@/components/page-header";
import { ThemeChoice } from "@/components/theme-choice";
import { requireSignedIn, serverApi } from "@/lib/server-api";
import type { Account } from "@/lib/types";

export const metadata: Metadata = { title: "Settings" };

export default async function SettingsPage() {
  await requireSignedIn();
  const account = await serverApi<Account>("/api/account");
  if (!account) redirect("/sign-in?next=%2Fsettings"); // it ended just now
  // Listed here and not in the browser, whose list can differ.
  const timezones = [...new Set(["UTC", ...Intl.supportedValuesOf("timeZone"), account.timezone])].sort();
  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid max-w-md gap-8 px-4 pb-8 sm:px-6">
        <ThemeChoice />
        <PreferenceChoice
          label="Time zone"
          name="timezone"
          current={account.timezone}
          options={timezones.map((name) => ({ value: name, text: name.replaceAll("_", " ") }))}
        />
        <PreferenceChoice
          label="Keep pictures for"
          name="keep_pictures_days"
          current={account.keep_pictures_days}
          options={[
            { value: 30, text: "30 days" },
            { value: 90, text: "90 days" },
            { value: 365, text: "1 year" },
          ]}
        />
        <Alerts account={account} />
        <Ai />
        <Cloudflare />
        <PasswordForm />
        <SignOut />
      </div>
    </>
  );
}
