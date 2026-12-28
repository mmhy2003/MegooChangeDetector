"use client";

import { Bell } from "lucide-react";
import { useState, useSyncExternalStore, type ReactNode } from "react";

import { Channel } from "@/app/(app)/settings/alerts/channel";
import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { useAction } from "@/components/use-action";
import { api } from "@/lib/api";
import { when } from "@/lib/dates";
import { pushSupport, turnOff, turnOn, type PushSupport } from "@/lib/push";
import type { Account, AlertChannel, AlertDevice } from "@/lib/types";

const never = () => () => {};

const WHY_NOT: Record<Exclude<PushSupport, "ready">, ReactNode> = {
  insecure: "Alerts on this device need a secure address (https). Telegram works without one.",
  blocked: "Notifications are blocked for this site. Allow them in your browser's settings.",
  unsupported: "This browser can't show alerts while the app is closed. Telegram works everywhere.",
  "install-first": (
    <>
      On an iPhone, first add Change Detector to the Home Screen:
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        <li>Tap Share.</li>
        <li>Tap “Add to Home Screen”.</li>
        <li>Open it from there, where it&apos;s called Detector, and come back to Alerts in Settings.</li>
      </ol>
    </>
  ),
};

export function AppAlerts({ channel, devices, timezone }: { channel: AlertChannel; devices: AlertDevice[]; timezone: string }) {
  // Only the browser knows, so the server leaves it open.
  const support = useSyncExternalStore(never, pushSupport, () => undefined);
  const { busy, error, act } = useAction();
  const [sentTo, setSentTo] = useState<string>();
  const isOn = devices.some((device) => device.this_one);

  const start = () =>
    act(async () => {
      await turnOn();
      // Links in alerts need it, and some push services want to know who sends.
      const { protocol, origin } = window.location;
      const { app_address } = await api<Account>("/api/account");
      if (!app_address && protocol === "https:") {
        await api("/api/account", { method: "PATCH", body: { app_address: origin } });
      }
    });

  const test = async (device: AlertDevice) => {
    setSentTo(undefined);
    if (await act(() => api(`/api/push/devices/${device.id}/test`, { method: "POST" }))) setSentTo(device.id);
  };

  const remove = (device: AlertDevice) =>
    act(async () => {
      await api(`/api/push/devices/${device.id}`, { method: "DELETE" });
      if (device.this_one) await turnOff();
    });

  return (
    <Channel title="App alerts" setting="push_on" label="Send app alerts" channel={channel}>
      {support && support !== "ready" && !isOn && <div className="text-sm">{WHY_NOT[support]}</div>}
      {support === "blocked" && isOn && <p className="text-sm">{WHY_NOT.blocked}</p>}
      {support === "ready" && !isOn && (
        <Button disabled={busy} onClick={start}>
          <Bell aria-hidden="true" />
          Turn on for this device
        </Button>
      )}
      <FormError>{error}</FormError>
      {devices.length > 0 && (
        <ul aria-label="Devices that get alerts" className="grid divide-y">
          {devices.map((device) => (
            <li key={device.id} className="grid gap-2 py-3 first:pt-0 last:pb-0">
              <div>
                <p className="font-medium wrap-anywhere">
                  {device.name}
                  {device.this_one && " (this device)"}
                </p>
                <p className="text-sm text-muted-foreground">
                  {device.last_sent_at ? `Last alert ${when(device.last_sent_at, timezone)}` : "No alerts yet"}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" disabled={busy} aria-label={`Send test to ${device.name}`} onClick={() => test(device)}>
                  Send test
                </Button>
                <Button variant="ghost" disabled={busy} aria-label={`Remove ${device.name}`} onClick={() => remove(device)}>
                  Remove
                </Button>
              </div>
              <p role="status" className="text-sm empty:hidden">
                {sentTo === device.id && "Sent. It should arrive in a moment."}
              </p>
            </li>
          ))}
        </ul>
      )}
    </Channel>
  );
}
