import { Activity, Eye, Lock, SlidersHorizontal, type LucideIcon } from "lucide-react";

export const NAVIGATION: { href: string; label: string; icon: LucideIcon }[] = [
  { href: "/", label: "Changes", icon: Activity },
  { href: "/watches", label: "Watches", icon: Eye },
  { href: "/logins", label: "Logins", icon: Lock },
  { href: "/settings", label: "Settings", icon: SlidersHorizontal },
];

export function isCurrent(href: string, path: string): boolean {
  if (href === "/") return path === "/" || path.startsWith("/changes/"); // they open next to the list
  return path === href || path.startsWith(`${href}/`);
}
