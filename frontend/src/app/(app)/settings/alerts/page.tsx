import type { Metadata } from "next";

import { Alerts } from "@/app/(app)/settings/alerts/alerts";
import { SectionPage } from "@/app/(app)/settings/section-page";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "Alerts" };

export default async function AlertsPage() {
  await requireSignedIn();
  return (
    <SectionPage title="Alerts">
      <Alerts />
    </SectionPage>
  );
}
