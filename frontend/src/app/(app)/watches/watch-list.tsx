"use client";

import { ListChecks } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";

import { SelectionBar } from "@/app/(app)/watches/selection-bar";
import { WatchFilters } from "@/app/(app)/watches/watch-filters";
import { WatchItem } from "@/app/(app)/watches/watch-item";
import { AddWatchLink } from "@/components/add-watch";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import type { Watch } from "@/lib/types";

type Props = { watches: Watch[]; tags: string[]; timezone: string; now: string; filters: boolean };

export function WatchList({ watches, tags, timezone, now, filters }: Props) {
  const select = useRef<HTMLButtonElement>(null);
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());

  // What has left the list isn't selected any more, also if it comes back later.
  const here = watches.filter((watch) => selected.has(watch.id));
  if (here.length < selected.size) setSelected(new Set(here.map((watch) => watch.id)));

  function stop() {
    setSelecting(false);
    setSelected(new Set());
    select.current?.focus();
  }

  return (
    <div
      onKeyDown={(event) => {
        // In a dialog, Escape only closes the dialog.
        if (event.key === "Escape" && selecting && !(event.target as Element).closest("dialog")) stop();
      }}
    >
      <PageHeader title="Watches">
        {(watches.length > 1 || selecting) && (
          <Button ref={select} variant="ghost" aria-label="Select" aria-pressed={selecting} className="max-sm:w-11 max-sm:px-0 aria-pressed:bg-accent" onClick={() => (selecting ? stop() : setSelecting(true))}>
            <ListChecks className="size-5" aria-hidden="true" />
            <span className="max-sm:hidden">Select</span>
          </Button>
        )}
        <AddWatchLink />
      </PageHeader>
      <div className="@container px-4 pb-8 sm:px-6">
        <div className="grid gap-4 pb-4">
          {filters && <WatchFilters tags={tags} />}
          {watches.length ? (
            <ul className="grid gap-2 lg:grid-cols-2">
              {watches.map((watch) => (
                <WatchItem
                  key={watch.id}
                  watch={watch}
                  timezone={timezone}
                  now={new Date(now)}
                  selection={
                    selecting
                      ? {
                          selected: selected.has(watch.id),
                          onChange: (chosen) => {
                            const next = new Set(selected);
                            if (chosen) next.add(watch.id);
                            else next.delete(watch.id);
                            setSelected(next);
                          },
                        }
                      : undefined
                  }
                />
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
        <SelectionBar
          open={selecting}
          selected={here}
          tags={tags}
          onAll={() => setSelected(new Set(here.length === watches.length ? [] : watches.map((watch) => watch.id)))}
          onDone={stop}
        />
      </div>
    </div>
  );
}
