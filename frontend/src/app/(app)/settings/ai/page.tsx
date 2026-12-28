import type { Metadata } from "next";

import { Ai } from "@/app/(app)/settings/ai/ai";
import { SectionPage } from "@/app/(app)/settings/section-page";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "AI" };

export default async function AiPage() {
  await requireSignedIn();
  return (
    <SectionPage title="AI">
      <Ai />
    </SectionPage>
  );
}
