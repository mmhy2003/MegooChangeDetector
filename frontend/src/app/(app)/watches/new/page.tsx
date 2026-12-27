import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { WatchForm } from "@/components/watch-form";
import { requireSignedIn, serverApi } from "@/lib/server-api";
import type { AiModel, Login } from "@/lib/types";

export const metadata: Metadata = { title: "New watch" };

export default async function NewWatchPage() {
  await requireSignedIn();
  const [logins, models] = await Promise.all([serverApi<Login[]>("/api/logins"), serverApi<AiModel[]>("/api/ai/models")]);
  return (
    <>
      <PageHeader title="New watch" back="/watches" />
      <WatchForm logins={logins ?? []} models={models ?? []} />
    </>
  );
}
