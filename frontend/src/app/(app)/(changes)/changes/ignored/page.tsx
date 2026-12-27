import type { Metadata } from "next";
import Link from "next/link";

import { Described } from "@/components/described";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { when } from "@/lib/dates";
import { getTimezone, requireSignedIn, serverApi } from "@/lib/server-api";
import type { ChangeList } from "@/lib/types";

export const metadata: Metadata = { title: "Ignored changes" };

export default async function IgnoredPage({ searchParams }: PageProps<"/changes/ignored">) {
  await requireSignedIn();
  const { before } = await searchParams;
  const place = typeof before === "string" ? `&before=${encodeURIComponent(before)}` : "";
  const [timezone, list] = await Promise.all([getTimezone(), serverApi<ChangeList>(`/api/changes?ignored=true${place}`)]);
  return (
    <>
      <PageHeader title="Ignored by AI" back="/" backOnlyOnPhones />
      <div className="grid gap-4 px-4 pb-8 sm:px-6">
        <p className="text-sm text-muted-foreground">
          These didn&apos;t seem to be what you asked for. If one was, open it and say so. AI remembers that for its watch.
        </p>
        {list?.changes.length ? (
          <ul className="divide-y rounded-lg border bg-card">
            {list.changes.map((change) => (
              <li key={change.id}>
                <Link
                  href={`/changes/${change.id}`}
                  prefetch={false}
                  className="grid min-h-11 gap-0.5 px-3 py-2.5 outline-offset-[-2px] hover:bg-accent focus-visible:outline-2"
                >
                  <span className="text-sm wrap-anywhere text-muted-foreground">
                    {change.watch.name}, {when(change.found_at, timezone)}
                  </span>
                  <span className="line-clamp-3 wrap-anywhere" dir="auto">
                    <Described {...change} />
                  </span>
                  <span className="text-sm wrap-anywhere text-muted-foreground" dir="auto">
                    {change.reason}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p>Nothing was ignored.</p>
        )}
        {list?.older && (
          <Button asChild variant="outline">
            <Link href={`/changes/ignored?before=${encodeURIComponent(list.older)}`}>Show older</Link>
          </Button>
        )}
      </div>
    </>
  );
}
