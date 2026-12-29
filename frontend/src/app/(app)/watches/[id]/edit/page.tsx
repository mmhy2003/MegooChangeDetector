import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { ApiForm } from "@/components/fetching/api-form";
import { PageHeader } from "@/components/page-header";
import { WatchForm } from "@/components/watch-form";
import { requireSignedIn, serverApi, serverApiOnce, titleOf } from "@/lib/server-api";
import type { AiModel, Login, Watch } from "@/lib/types";

export async function generateMetadata({ params }: PageProps<"/watches/[id]/edit">): Promise<Metadata> {
  return titleOf<Watch>(`/api/watches/${encodeURIComponent((await params).id)}`, ({ name }) => `Edit ${name}`, "Edit watch");
}

export default async function EditWatchPage({ params, searchParams }: PageProps<"/watches/[id]/edit">) {
  await requireSignedIn();
  const { id } = await params;
  const { pick, find, ready, choose } = await searchParams;
  const [watch, logins, models] = await Promise.all([
    serverApiOnce<Watch>(`/api/watches/${encodeURIComponent(id)}`),
    serverApi<Login[]>("/api/logins"),
    serverApi<AiModel[]>("/api/ai/models"),
  ]);
  if (!watch) notFound();
  return (
    <>
      <PageHeader title="Edit watch" back={`/watches/${watch.id}`} />
      {watch.kind === "api" ? (
        <ApiForm models={models ?? []} watch={watch} pickAgain={watch.areas.find((area) => area.id === pick)} fetches={choose !== undefined} />
      ) : (
        <WatchForm
          logins={logins ?? []}
          models={models ?? []}
          watch={watch}
          pickAgain={watch.areas.find((area) => area.id === pick)}
          askAi={find !== undefined}
          getReady={ready !== undefined}
        />
      )}
    </>
  );
}
