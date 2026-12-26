import { Eye } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { WatchFilters } from "@/app/(app)/watches/watch-filters";
import { WatchItem } from "@/app/(app)/watches/watch-item";
import { AddWatchLink } from "@/components/add-watch";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { getTimezone, requireSignedIn, serverApi } from "@/lib/server-api";
import type { Watch } from "@/lib/types";

export const metadata: Metadata = { title: "Watches" };

const FEW = 5; // a list this short needs no filters

export default async function WatchesPage({ searchParams }: PageProps<"/watches">) {
  await requireSignedIn();
  const asked = await searchParams;
  const filter = new URLSearchParams();
  for (const name of ["search", "tag", "state"]) {
    if (typeof asked[name] === "string" && asked[name]) filter.set(name, asked[name]);
  }
  const filtered = filter.size > 0;
  const [timezone, all, tags] = await Promise.all([
    getTimezone(),
    serverApi<Watch[]>("/api/watches"),
    serverApi<string[]>("/api/tags"),
  ]);
  const watches = filtered ? await serverApi<Watch[]>(`/api/watches?${filter}`) : all;

  if (!all?.length) {
    return (
      <>
        <PageHeader title="Watches">
          <AddWatchLink />
        </PageHeader>
        <EmptyState
          icon={Eye}
          title="Nothing to watch yet"
          action={
            <Button asChild>
              <Link href="/watches/new">Add a watch</Link>
            </Button>
          }
        >
          Pages you&apos;re watching will be listed here.
        </EmptyState>
      </>
    );
  }
  return (
    <>
      <PageHeader title="Watches">
        <AddWatchLink />
      </PageHeader>
      <div className="grid gap-4 px-4 pb-8 sm:px-6">
        {(filtered || all.length > FEW) && <WatchFilters tags={tags ?? []} />}
        {watches?.length ? (
          <ul className="grid gap-2 lg:grid-cols-2">
            {watches.map((watch) => (
              <WatchItem key={watch.id} watch={watch} timezone={timezone} />
            ))}
          </ul>
        ) : (
          <div className="grid justify-items-center gap-3 py-12 text-center">
            <p className="text-muted-foreground">No watch fits this.</p>
            <Button asChild variant="outline">
              <Link href="/watches">Show all</Link>
            </Button>
          </div>
        )}
      </div>
    </>
  );
}
