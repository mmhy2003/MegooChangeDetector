"use client";

import { useState, type ReactNode } from "react";

import { FormError } from "@/components/form";
import { useAction } from "@/components/use-action";
import { api } from "@/lib/api";
import type { AlertChannel } from "@/lib/types";

type Props = { title: string; setting: "push_on" | "telegram_on"; label: string; channel: AlertChannel; children: ReactNode };

/** One way to be alerted: what's wrong with it, how to set it up, and a switch. */
export function Channel({ title, setting, label, channel, children }: Props) {
  const { error, act } = useAction();
  // What was just chosen counts until the server says otherwise, so that the switch moves at once.
  const [server, setServer] = useState(channel.on);
  const [on, setOn] = useState(channel.on);
  if (server !== channel.on) {
    setServer(channel.on);
    setOn(channel.on);
  }

  async function choose(wanted: boolean) {
    setOn(wanted);
    const saved = await act(() => api("/api/account", { method: "PATCH", body: { [setting]: wanted } }));
    if (!saved) setOn(!wanted);
  }

  return (
    <div className="grid gap-3 rounded-xl border bg-card p-3">
      <h2 className="font-semibold">{title}</h2>
      <FormError>{channel.problem}</FormError>
      {children}
      {(channel.ready || channel.problem) && (
        <div className="border-t pt-2">
          <label className="flex min-h-11 cursor-pointer items-center justify-between gap-3 text-sm font-medium">
            {label}
            <input
              type="checkbox"
              role="switch"
              checked={on}
              onChange={(event) => choose(event.target.checked)}
              className="relative h-7 w-12 shrink-0 cursor-pointer appearance-none rounded-full border border-muted-foreground bg-muted outline-offset-2 transition-colors before:absolute before:top-1/2 before:left-1 before:size-5 before:-translate-y-1/2 before:rounded-full before:bg-muted-foreground before:transition-transform checked:border-primary checked:bg-primary checked:before:translate-x-[1.125rem] checked:before:bg-primary-foreground focus-visible:outline-2"
            />
          </label>
          <p className="text-sm text-muted-foreground">Each watch can differ, under its “More options”.</p>
        </div>
      )}
      <FormError>{error}</FormError>
    </div>
  );
}
