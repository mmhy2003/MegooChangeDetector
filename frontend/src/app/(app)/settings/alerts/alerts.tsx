import { AppAddress } from "@/app/(app)/settings/alerts/app-address";
import { AppAlerts } from "@/app/(app)/settings/alerts/app-alerts";
import { TelegramAlerts } from "@/app/(app)/settings/alerts/telegram-alerts";
import { serverApi } from "@/lib/server-api";
import type { Account, AlertChannels, AlertDevice, TelegramState } from "@/lib/types";

export async function Alerts() {
  const [account, channels, devices, telegram] = await Promise.all([
    serverApi<Account>("/api/account"),
    serverApi<AlertChannels>("/api/alerts/channels"),
    serverApi<AlertDevice[]>("/api/push/devices"),
    serverApi<TelegramState>("/api/telegram"),
  ]);
  if (!account || !channels || !devices || !telegram) return null; // signed out just now
  return (
    <>
      <p className="text-sm text-muted-foreground">Hear about changes when Change Detector is closed.</p>
      <AppAlerts channel={channels.push} devices={devices} clock={{ timezone: account.timezone, time_format: account.time_format }} />
      <TelegramAlerts channel={channels.telegram} telegram={telegram} />
      <AppAddress key={account.app_address} current={account.app_address} />
    </>
  );
}
