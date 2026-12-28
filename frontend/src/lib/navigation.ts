import { Activity, Eye, Lock, SlidersHorizontal, type LucideIcon } from "lucide-react";

/** `moves`: what the icon does when it's clicked. globals.css has the movements, for the parts of just these icons. */
export const NAVIGATION: { href: string; label: string; icon: LucideIcon; moves: "draw" | "blink" | "unlock" | "slide" }[] = [
  { href: "/", label: "Changes", icon: Activity, moves: "draw" },
  { href: "/watches", label: "Watches", icon: Eye, moves: "blink" },
  { href: "/logins", label: "Logins", icon: Lock, moves: "unlock" },
  { href: "/settings", label: "Settings", icon: SlidersHorizontal, moves: "slide" },
];

export function isCurrent(href: string, path: string): boolean {
  if (href === "/") return path === "/" || path.startsWith("/changes/"); // they open next to the list
  return path === href || path.startsWith(`${href}/`);
}
