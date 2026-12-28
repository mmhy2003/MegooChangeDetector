"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { NO_ALERTS } from "@/lib/no-alerts";
import type { AlertChannels } from "@/lib/types";

/** On top of the home screen when alerts don't arrive, or can't. */
export function AlertNotices({ channels, putAway }: { channels: AlertChannels; putAway: boolean }) {
  const broken = [
    { name: "App alerts", ...channels.push },
    { name: "Telegram alerts", ...channels.telegram },
  ].filter(({ problem, used }) => problem && used);
  if (broken.length > 0) return broken.map(({ name, problem }) => <Broken key={name} name={name} problem={problem!} />);
  return channels.push.ready || channels.telegram.ready || putAway ? null : <AlertsAreOff />;
}

function Broken({ name, problem }: { name: string; problem: string }) {
  return (
    <div className="grid gap-1 rounded-xl bg-attention-surface p-3 text-attention-surface-foreground">
      <p className="font-semibold">{name} aren&apos;t arriving</p>
      <p className="text-sm">{problem}</p>
      <div className="mt-2 grid sm:justify-items-start">
        <Button asChild variant="destructive">
          <Link href="/settings/alerts">See the settings</Link>
        </Button>
      </div>
    </div>
  );
}

function AlertsAreOff() {
  const [putAway, setPutAway] = useState(false);
  if (putAway) return null;
  return (
    <div className="grid gap-2 rounded-xl border bg-card p-3">
      <p className="text-sm">
        <span className="font-semibold">Alerts are off.</span> <span>Turn them on to hear about changes when Change Detector is closed.</span>
      </p>
      <div className="flex flex-wrap gap-2">
        <Button asChild>
          <Link href="/settings/alerts">Turn on</Link>
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            document.cookie = `${NO_ALERTS}=1; path=/; max-age=${60 * 60 * 24 * 365}; samesite=lax`;
            setPutAway(true);
          }}
        >
          Not now
        </Button>
      </div>
    </div>
  );
}
