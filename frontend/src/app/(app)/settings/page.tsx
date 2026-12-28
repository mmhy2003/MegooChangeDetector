import type { Metadata } from "next";

import { General } from "@/app/(app)/settings/general/general";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "Settings" };

/** On a phone only the list is shown, which is in the layout. Where there's room, General is next to it. */
export default async function SettingsPage() {
  await requireSignedIn();
  return <General level={2} />;
}
