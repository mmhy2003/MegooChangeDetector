import Link from "next/link";

import { forHowLong, when } from "@/lib/dates";
import type { Watch } from "@/lib/types";
import { cn } from "@/lib/utils";

const RECENT = 24 * 60 * 60 * 1000;

/** What's going on with a watch, in one line. */
function happening(watch: Watch, timezone: string, now: Date): string {
  if (watch.problem) return watch.problem.title;
  if (watch.paused) return "Paused";
  if (watch.checking) return watch.last_checked_at ? "Checking now…" : "Reading it for the first time…";
  const { last_change: change } = watch;
  if (change && now.getTime() - Date.parse(change.found_at) < RECENT) {
    return `Changed ${when(change.found_at, timezone, now)}, was ${change.before || "empty"}`;
  }
  if (!change && now.getTime() - Date.parse(watch.created_at) < RECENT) return "No change yet";
  return `No change for ${forHowLong(change?.found_at ?? watch.created_at, now)}`;
}

export function WatchItem({ watch, timezone }: { watch: Watch; timezone: string }) {
  const text = watch.areas[0].text;
  const isNew = watch.last_change?.read === false;
  return (
    <li className="min-w-0">
      <Link
        href={`/watches/${watch.id}`}
        className="grid h-full min-w-0 content-start gap-0.5 rounded-xl border bg-card px-3 py-2.5 outline-offset-2 hover:bg-accent focus-visible:outline-2"
      >
        <span className="line-clamp-2 text-sm wrap-anywhere text-muted-foreground">{watch.name}</span>
        <span className="truncate text-base font-semibold" dir="auto">
        {text === null ? "…" : text === "" ? <span className="text-muted-foreground">Empty</span> : isNew ? <Mark>{text}</Mark> : text}
        </span>
        <span className={cn("line-clamp-2 text-sm wrap-anywhere", watch.problem ? "font-medium text-attention" : "text-muted-foreground")}>
          {happening(watch, timezone, new Date())}
        </span>
      </Link>
    </li>
  );
}

function Mark({ children }: { children: string }) {
  return <mark className="rounded-sm bg-highlight px-1 text-highlight-foreground">{children}</mark>;
}
