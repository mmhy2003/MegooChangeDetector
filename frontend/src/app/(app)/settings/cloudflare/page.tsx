import type { Metadata } from "next";

import { Cloudflare } from "@/app/(app)/settings/cloudflare/cloudflare";
import { SectionPage } from "@/app/(app)/settings/section-page";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "Cloudflare" };

export default async function CloudflarePage() {
  await requireSignedIn();
  return (
    <SectionPage title="Cloudflare">
      <Cloudflare />
    </SectionPage>
  );
}
