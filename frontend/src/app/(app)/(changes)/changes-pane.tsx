"use client";

import { Activity } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { AddWatchLink } from "@/components/add-watch";
import { Described } from "@/components/described";
import { EmptyState } from "@/components/empty-state";
import { FormError } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { dayOf, timeOf } from "@/lib/dates";
import type { ChangeList, ChangeListed, Clock } from "@/lib/types";
import { cn } from "@/lib/utils";

type Props = { list: ChangeList; clock: Clock; now: string; attention: ReactNode; children: ReactNode };

export function ChangesPane({ list, clock, now, attention, children }: Props) {
  const router = useRouter();
  const open = usePathname().match(/^\/changes\/(.+)$/)?.[1];
  // What "Show older" brought. The start of the list comes from the server and stays up to date.
  const [older, setOlder] = useState<{ changes: ChangeListed[]; next: string | null }>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  // Changes from "Show older" don't hear from the server that they've been read.
  const [opened, setOpened] = useState(new Set<string>());
  if (open && !opened.has(open)) setOpened(new Set([...opened, open]));

  // On a phone the open change takes the place of the list, which would then start at the top again.
  const leftAt = useRef<number>(undefined);
  useLayoutEffect(() => {
    if (open || leftAt.current === undefined) return;
    const top = leftAt.current;
    leftAt.current = undefined;
    window.scrollTo(0, top);
    const again = requestAnimationFrame(() => window.scrollTo(0, top)); // after the browser's own attempt
    return () => cancelAnimationFrame(again);
  }, [open]);

  const known = new Set(list.changes.map((change) => change.id));
  const changes = [...list.changes, ...(older?.changes.filter((change) => !known.has(change.id)) ?? [])];
  const next = older ? older.next : list.older;
  const days = new Map<string, ChangeListed[]>();
  for (const change of changes) {
    const day = dayOf(change.found_at, clock.timezone, new Date(now));
    days.set(day, [...(days.get(day) ?? []), change]);
  }

  async function act(work: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await work();
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const showOlder = () =>
    act(async () => {
      const more = await api<ChangeList>(`/api/changes?before=${encodeURIComponent(next!)}`);
      setOlder({ changes: [...(older?.changes ?? changes), ...more.changes], next: more.older });
    });

  const markAllRead = () =>
    act(async () => {
      await api("/api/changes/read-all", { method: "POST" });
      setOlder((older) => older && { ...older, changes: older.changes.map((change) => ({ ...change, read: true })) });
      router.refresh();
    });

  const DayHeading = open ? "h3" : "h2"; // one level below that of "Changes"
  return (
    <div className="sm:grid sm:h-dvh sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] sm:grid-rows-[minmax(0,1fr)]">
      <section
        aria-label="All changes"
        onClickCapture={() => (leftAt.current = open ? leftAt.current : window.scrollY)}
        // relative: labels for screen readers would otherwise make the page around it taller.
        className={cn("relative min-w-0 sm:overflow-y-auto sm:border-r", open && "max-sm:hidden")}
      >
        <PageHeader title="Changes" level={open ? 2 : 1}>
          <AddWatchLink />
        </PageHeader>
        <div className="grid gap-3 px-4 pb-6 sm:px-6">
          {attention}
          <FormError>{error}</FormError>
          {list.ignored > 0 && (
            <Link href="/changes/ignored" className="flex min-h-11 items-center text-sm underline underline-offset-4 outline-offset-2 focus-visible:outline-2">
              {list.ignored} {list.ignored === 1 ? "change" : "changes"} ignored this week
            </Link>
          )}
          {list.unread > 0 && (
            <Button variant="outline" disabled={busy} onClick={markAllRead}>
              Mark all as read
            </Button>
          )}
        </div>
        {changes.length === 0 ? (
          <EmptyState
            icon={Activity}
            title="No changes yet"
            action={
              <Button asChild variant="outline">
                <Link href="/watches/new">Add a watch</Link>
              </Button>
            }
          >
            When a page you&apos;re watching changes, it shows up here.
          </EmptyState>
        ) : (
          [...days].map(([day, changes]) => (
            <section key={day} className="px-4 pb-4 sm:px-6">
              <DayHeading className="py-1 text-sm font-semibold">{day}</DayHeading>
              <ul className="divide-y">
                {changes.map((change) => (
                  <li key={change.id}>
                    <Entry change={{ ...change, read: change.read || opened.has(change.id) }} time={timeOf(change.found_at, clock)} isOpen={change.id === open} />
                  </li>
                ))}
              </ul>
            </section>
          ))
        )}
        {next && (
          <div className="grid px-4 pb-8 sm:px-6">
            <Button variant="outline" disabled={busy} onClick={showOlder}>
              Show older
            </Button>
          </div>
        )}
      </section>
      <div className={cn("relative min-w-0 sm:overflow-y-auto", !open && "max-sm:hidden")}>{children}</div>
    </div>
  );
}

function Entry({ change, time, isOpen }: { change: ChangeListed; time: string; isOpen: boolean }) {
  return (
    <Link
      href={`/changes/${change.id}`}
      aria-current={isOpen ? "true" : undefined}
      prefetch={false}
      className="-mx-2 grid gap-0.5 rounded-lg px-2 py-3 outline-offset-[-2px] hover:bg-accent focus-visible:outline-2 aria-[current=true]:bg-accent"
    >
      {/* With large text on a narrow phone, it takes more than one line. */}
      <span className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-2 text-sm text-muted-foreground">
        <span className="min-w-0 flex-[1_1_4rem] truncate">{change.watch.name}</span>
        <span className="flex min-w-0 flex-wrap items-center justify-end gap-x-1.5">
          {change.delivery === "failed" && <span className="font-medium text-attention">Not delivered</span>}
          {time}
          {!change.read && (
            <span className="size-2.5 rounded-full bg-primary">
              <span className="sr-only">Unread</span>
            </span>
          )}
        </span>
      </span>
      <span className={cn("line-clamp-3 wrap-anywhere", !change.read && "font-semibold")} dir="auto">
        <Described {...change} />
      </span>
      {change.verdict === "waiting" && <span className="text-sm text-muted-foreground">AI is looking at this change.</span>}
    </Link>
  );
}
