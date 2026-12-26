import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { WatchForm } from "@/components/watch-form";
import { requireSignedIn } from "@/lib/server-api";

export const metadata: Metadata = { title: "New watch" };

export default async function NewWatchPage() {
  await requireSignedIn();
  return (
    <>
      <PageHeader title="New watch" back="/watches" />
      <WatchForm />
    </>
  );
}
