import { redirect } from "next/navigation";

import { PreferenceChoice } from "@/app/(app)/settings/general/preference-choice";
import { SectionPage } from "@/app/(app)/settings/section-page";
import { ThemeChoice } from "@/components/theme-choice";
import { serverApi } from "@/lib/server-api";
import type { Account } from "@/lib/types";

export async function General({ level }: { level?: 1 | 2 }) {
  const account = await serverApi<Account>("/api/account");
  if (!account) redirect("/sign-in?next=%2Fsettings%2Fgeneral"); // it ended just now
  // Listed here and not in the browser, whose list can differ.
  const timezones = [...new Set(["UTC", ...Intl.supportedValuesOf("timeZone"), account.timezone])].sort();
  return (
    <SectionPage title="General" level={level}>
      <ThemeChoice />
      <PreferenceChoice
        label="Time zone"
        name="timezone"
        current={account.timezone}
        options={timezones.map((name) => ({ value: name, text: name.replaceAll("_", " ") }))}
      />
      <PreferenceChoice
        label="Time format"
        name="time_format"
        current={account.time_format}
        options={[
          { value: "24h", text: "24 hours (16:30)" },
          { value: "12h", text: "AM/PM (4:30 PM)" },
        ]}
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
    </SectionPage>
  );
}
