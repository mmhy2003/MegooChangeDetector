import type { Metadata } from "next";

import { General } from "@/app/(app)/settings/general/general";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "General" };

export default async function GeneralPage() {
  await requireSignedIn();
  return <General />;
}
