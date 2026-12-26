import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { requireSignedIn, serverApi } from "@/lib/server-api";
import type { Watch } from "@/lib/types";

export const metadata: Metadata = { title: "Watch" };

export default async function WatchPage({ params }: PageProps<"/watches/[id]">) {
  await requireSignedIn();
  const { id } = await params;
  const watch = await serverApi<Watch>(`/api/watches/${encodeURIComponent(id)}`);
  if (!watch) notFound();
  return (
    <>
      <PageHeader title={watch.name} back="/watches" />
      <dl className="grid max-w-3xl gap-3 px-4 sm:px-6">
        {watch.areas.map((area) => (
          <div key={area.id} className="rounded-lg border bg-card p-3">
            <dt className="text-sm text-muted-foreground">{area.name}</dt>
            <dd className="font-semibold wrap-anywhere whitespace-pre-line" dir="auto">
              {area.text ?? "Reading it for the first time…"}
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}
