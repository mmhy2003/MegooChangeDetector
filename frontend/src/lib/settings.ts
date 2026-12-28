import { Bell, ShieldCheck, SlidersHorizontal, Sparkles, UserRound, type LucideIcon } from "lucide-react";

import type { AlertChannels, CloudflareState } from "@/lib/types";

export type SectionName = "general" | "alerts" | "ai" | "cloudflare" | "account";

/** The pages below /settings. */
export const SECTIONS: { name: SectionName; label: string; about: string; icon: LucideIcon }[] = [
  { name: "general", label: "General", about: "Appearance, time zone, pictures", icon: SlidersHorizontal },
  { name: "alerts", label: "Alerts", about: "App alerts, Telegram", icon: Bell },
  { name: "ai", label: "AI", about: "Models", icon: Sparkles },
  { name: "cloudflare", label: "Cloudflare", about: "FlareSolverr", icon: ShieldCheck },
  { name: "account", label: "Account", about: "Password, sign out", icon: UserRound },
];

type Found = { channels: AlertChannels | null; aiProblems: string[] | null; cloudflare: CloudflareState | null };

/** The sections with a problem, by the rules of the home screen. Null: signed out just now. */
export function needsUser({ channels, aiProblems, cloudflare }: Found): SectionName[] {
  const needs: SectionName[] = [];
  if (channels && [channels.push, channels.telegram].some(({ problem, used }) => problem && used)) needs.push("alerts");
  if (aiProblems?.length) needs.push("ai");
  if (cloudflare?.state === "not_answering") needs.push("cloudflare");
  return needs;
}
