import Link from "next/link";
import { useId } from "react";

import { MARK } from "@/components/mark";
import { forHowLong, when } from "@/lib/dates";
import type { Clock, Watch } from "@/lib/types";
import { cn } from "@/lib/utils";

const RECENT = 24 * 60 * 60 * 1000;

const recentChange = ({ last_change: change }: Watch, now: Date) =>
  change && now.getTime() - Date.parse(change.found_at) < RECENT ? change : null;

const waits = ({ login, paused }: Watch) => login !== null && login.state !== "ready" && !paused;

/** What's going on with a watch, in one line. */
function happening(watch: Watch, clock: Clock, now: Date): string {
  if (watch.problem) return `${watch.paused ? "Paused. " : ""}${watch.problem.title}`;
  if (watch.paused) return "Paused";
  if (waits(watch)) return `Waits for you to sign in to ${watch.login!.name}`;
  if (watch.checking) return watch.last_checked_at ? "Checking now…" : "Reading it for the first time…";
  const recent = recentChange(watch, now);
  if (recent) return `Changed ${when(recent.found_at, clock, now)}${recent.before === null ? "" : `, was ${recent.before || "empty"}`}`;
  const { last_change: change } = watch;
  if (!change && now.getTime() - Date.parse(watch.created_at) < RECENT) return "No change yet";
  return `No change for ${forHowLong(change?.found_at ?? watch.created_at, now)}`;
}

type Props = {
  watch: Watch;
  clock: Clock;
  now: Date; // the server's, so that the browser draws the same
  /** While watches are being selected, each is a checkbox instead of a link. */
  selection?: { selected: boolean; onChange: (selected: boolean) => void };
};

const CARD = "h-full min-w-0 rounded-xl border bg-card px-3 py-2.5 outline-offset-2 hover:bg-accent";

export function WatchItem({ watch, clock, now, selection }: Props) {
  const nameId = useId();
  // The area that changed says more than the first one.
  const change = recentChange(watch, now);
  const [first] = watch.areas;
  const isMedia = first.show_as !== "text" && first.now !== null;
  const text = change ? change.after : isMedia && !first.address ? "" : first.now;
  const picture = change ? change.picture_id : first.show_as === "picture" && first.address ? first.picture_id : null;
  const isNew = change?.read === false;
  const content = (
    <>
      <span id={nameId} dir="auto" className="line-clamp-2 text-sm wrap-anywhere text-muted-foreground">
        {watch.name}
      </span>
      <span className="truncate text-base font-semibold" dir="auto">
        {picture ? (
          // eslint-disable-next-line @next/next/no-img-element -- it's private, and small already
          <img src={`/api/pictures/${picture}`} alt={change ? change.after : first.name} className={cn("my-0.5 h-11 w-auto max-w-full rounded-md border bg-white object-contain", isNew && "outline-2 outline-highlight")} />
        ) : text === null ? "…" : text === "" ? <span className="text-muted-foreground">Empty now</span> : isNew ? <Mark>{text}</Mark> : text}
      </span>
      <span className={cn("line-clamp-2 text-sm wrap-anywhere", watch.problem || waits(watch) ? "font-medium text-attention" : "text-muted-foreground")}>
        {happening(watch, clock, now)}
      </span>
      <span className="text-sm text-muted-foreground">
        {watch.last_checked_at ? `Checked ${when(watch.last_checked_at, clock, now)}` : "Not checked yet"}
      </span>
    </>
  );
  return (
    <li className="min-w-0">
      {selection ? (
        <label className={cn(CARD, "flex cursor-pointer gap-3 has-checked:border-primary has-checked:bg-accent has-focus-visible:outline-2")}>
          <input
            type="checkbox"
            aria-labelledby={nameId}
            checked={selection.selected}
            onChange={(event) => selection.onChange(event.target.checked)}
            className="mt-0.5 size-5 shrink-0 accent-primary outline-none"
          />
          <span className="grid min-w-0 flex-1 content-start gap-0.5">{content}</span>
        </label>
      ) : (
        <Link href={`/watches/${watch.id}`} prefetch={false} className={cn(CARD, "grid content-start gap-0.5 focus-visible:outline-2")}>
          {content}
        </Link>
      )}
    </li>
  );
}

function Mark({ children }: { children: string }) {
  return <mark className={MARK}>{children}</mark>;
}
