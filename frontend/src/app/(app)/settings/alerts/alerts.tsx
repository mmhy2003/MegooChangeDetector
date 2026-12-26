import { AppAddress } from "@/app/(app)/settings/alerts/app-address";
import { AppAlerts } from "@/app/(app)/settings/alerts/app-alerts";
import { TelegramAlerts } from "@/app/(app)/settings/alerts/telegram-alerts";
import { serverApi } from "@/lib/server-api";
import type { Account, AlertChannels, AlertDevice, TelegramState } from "@/lib/types";

/** The part of Settings about alerts. The home screen leads here. */
export async function Alerts({ account }: { account: Account }) {
  const [channels, devices, telegram] = await Promise.all([
    serverApi<AlertChannels>("/api/alerts/channels"),
    serverApi<AlertDevice[]>("/api/push/devices"),
    serverApi<TelegramState>("/api/telegram"),
  ]);
  if (!channels || !devices || !telegram) return null; // signed out just now
  return (
    <section aria-labelledby="alerts" className="grid gap-6">
      <div className="grid gap-1">
        <h2 id="alerts" className="scroll-mt-4 font-semibold">
          Alerts
        </h2>
        <p className="text-sm text-muted-foreground">Hear about changes when Megoo is closed.</p>
      </div>
      <AppAlerts channel={channels.push} devices={devices} timezone={account.timezone} />
      <TelegramAlerts channel={channels.telegram} telegram={telegram} />
      <AppAddress key={account.app_address} current={account.app_address} />
    </section>
  );
}
