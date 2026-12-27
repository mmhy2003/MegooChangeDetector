import { Eye } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { WatchList } from "@/app/(app)/watches/watch-list";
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
    <WatchList watches={watches ?? []} tags={tags ?? []} timezone={timezone} now={new Date().toISOString()} filters={filtered || all.length > FEW} />
  );
}
