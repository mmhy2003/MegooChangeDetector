import Link from "next/link";

import { MARK } from "@/components/mark";
import { forHowLong, when } from "@/lib/dates";
import type { Watch } from "@/lib/types";
import { cn } from "@/lib/utils";

const RECENT = 24 * 60 * 60 * 1000;

const recentChange = ({ last_change: change }: Watch, now: Date) =>
  change && now.getTime() - Date.parse(change.found_at) < RECENT ? change : null;

const waits = ({ login, paused }: Watch) => login !== null && login.state !== "ready" && !paused;

/** What's going on with a watch, in one line. */
function happening(watch: Watch, timezone: string, now: Date): string {
  if (watch.problem) return watch.problem.title;
  if (watch.paused) return "Paused";
  if (waits(watch)) return `Waits for you to sign in to ${watch.login!.name}`;
  if (watch.checking) return watch.last_checked_at ? "Checking now…" : "Reading it for the first time…";
  const recent = recentChange(watch, now);
  if (recent) return `Changed ${when(recent.found_at, timezone, now)}, was ${recent.before || "empty"}`;
  const { last_change: change } = watch;
  if (!change && now.getTime() - Date.parse(watch.created_at) < RECENT) return "No change yet";
  return `No change for ${forHowLong(change?.found_at ?? watch.created_at, now)}`;
}

export function WatchItem({ watch, timezone }: { watch: Watch; timezone: string }) {
  const now = new Date();
  // The area that changed says more than the first one.
  const change = recentChange(watch, now);
  const text = change ? change.after : watch.areas[0].text;
  const isNew = change?.read === false;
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
        <span className={cn("line-clamp-2 text-sm wrap-anywhere", watch.problem || waits(watch) ? "font-medium text-attention" : "text-muted-foreground")}>
          {happening(watch, timezone, now)}
        </span>
      </Link>
    </li>
  );
}

function Mark({ children }: { children: string }) {
  return <mark className={MARK}>{children}</mark>;
}
