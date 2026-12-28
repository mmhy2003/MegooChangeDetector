import { SettingsPane } from "@/app/(app)/settings/settings-pane";
import { requireSignedIn, serverApi } from "@/lib/server-api";
import { needsUser } from "@/lib/settings";
import type { AlertChannels, CloudflareState } from "@/lib/types";

/** The list of sections, with the open one next to it, or in place of it on a phone. */
export default async function SettingsLayout({ children }: LayoutProps<"/settings">) {
  await requireSignedIn();
  const [channels, aiProblems, cloudflare] = await Promise.all([
    serverApi<AlertChannels>("/api/alerts/channels"),
    serverApi<string[]>("/api/ai/problems"),
    serverApi<CloudflareState>("/api/cloudflare"),
  ]);
  return <SettingsPane needs={needsUser({ channels, aiProblems, cloudflare })}>{children}</SettingsPane>;
}
