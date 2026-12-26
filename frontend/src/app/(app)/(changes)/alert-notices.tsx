"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import type { AlertChannels } from "@/lib/types";

const PUT_AWAY = "megoo-no-alerts"; // on this device
const listeners = new Set<() => void>();

function listen(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** On top of the home screen when alerts don't arrive, or can't. */
export function AlertNotices({ channels }: { channels: AlertChannels }) {
  const broken = [
    { name: "App alerts", ...channels.push },
    { name: "Telegram alerts", ...channels.telegram },
  ].filter(({ problem, used }) => problem && used);
  if (broken.length > 0) return broken.map(({ name, problem }) => <Broken key={name} name={name} problem={problem!} />);
  return channels.push.ready || channels.telegram.ready ? null : <AlertsAreOff />;
}

function Broken({ name, problem }: { name: string; problem: string }) {
  return (
    <div className="grid gap-1 rounded-xl bg-attention-surface p-3 text-attention-surface-foreground">
      <p className="font-semibold">{name} aren&apos;t arriving</p>
      <p className="text-sm">{problem}</p>
      <div className="mt-2 grid sm:justify-items-start">
        <Button asChild variant="destructive">
          <Link href="/settings#alerts">See the settings</Link>
        </Button>
      </div>
    </div>
  );
}

function AlertsAreOff() {
  // The server can't know, so it's left out until the browser takes over.
  const putAway = useSyncExternalStore(listen, () => localStorage.getItem(PUT_AWAY) !== null, () => true);
  if (putAway) return null;
  return (
    <div className="grid gap-2 rounded-xl border bg-card p-3">
      <p className="text-sm">
        <span className="font-semibold">Alerts are off.</span> <span>Turn them on to hear about changes when Megoo is closed.</span>
      </p>
      <div className="flex flex-wrap gap-2">
        <Button asChild>
          <Link href="/settings#alerts">Turn on</Link>
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            localStorage.setItem(PUT_AWAY, "1");
            listeners.forEach((listener) => listener());
          }}
        >
          Not now
        </Button>
      </div>
    </div>
  );
}
