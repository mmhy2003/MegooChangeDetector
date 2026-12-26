import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { WatchForm } from "@/components/watch-form";
import { requireSignedIn, serverApi } from "@/lib/server-api";
import type { Login, Watch } from "@/lib/types";

export const metadata: Metadata = { title: "Edit watch" };

export default async function EditWatchPage({ params, searchParams }: PageProps<"/watches/[id]/edit">) {
  await requireSignedIn();
  const { id } = await params;
  const { pick } = await searchParams;
  const [watch, logins] = await Promise.all([
    serverApi<Watch>(`/api/watches/${encodeURIComponent(id)}`),
    serverApi<Login[]>("/api/logins"),
  ]);
  if (!watch) notFound();
  return (
    <>
      <PageHeader title="Edit watch" back={`/watches/${watch.id}`} />
      <WatchForm logins={logins ?? []} watch={watch} pickAgain={watch.areas.find((area) => area.id === pick)} />
    </>
  );
}
