"use client";

import { PanelLeft } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { Logo } from "@/components/logo";
import { ThemeChoice } from "@/components/theme-choice";
import { Button } from "@/components/ui/button";
import { NARROW_MENU, NARROW_MENU_SECONDS } from "@/lib/narrow-menu";
import { isCurrent, NAVIGATION } from "@/lib/navigation";

/**
 * Tabs at the bottom of a phone, a narrow menu beside an unfolded one, a full menu on a desktop, which can be collapsed.
 * Only the styling changes, so folding the phone never rebuilds the page and loses typed text.
 *
 * With very large text on a narrow phone, four tabs don't fit next to each other. Then it's two rows of words.
 * In a low window, such as that of a folded phone held sideways, the logo makes room for the last entry. The button stays.
 */
export function AppNav({ narrow = false }: { narrow?: boolean }) {
  const path = usePathname();
  const [collapsed, setCollapsed] = useState(narrow);
  const [clicks, setClicks] = useState<Record<string, number>>({});
  const what = collapsed ? "Expand menu" : "Collapse menu";

  function toggle() {
    document.cookie = `${NARROW_MENU}=1; path=/; max-age=${collapsed ? 0 : NARROW_MENU_SECONDS}; samesite=lax`;
    setCollapsed(!collapsed);
  }

  return (
    <nav
      aria-label="Main"
      data-menu={collapsed ? "narrow" : "full"}
      className="@container fixed inset-x-0 bottom-0 z-10 border-t bg-card pb-[env(safe-area-inset-bottom)] sm:sticky sm:top-0 sm:flex sm:h-dvh sm:flex-col sm:w-20 sm:shrink-0 sm:overflow-x-hidden sm:overflow-y-auto sm:border-t-0 sm:border-r sm:pb-0 sm:transition-[width] sm:duration-200 full:w-60"
    >
      <div className="hidden flex-col items-center gap-2.5 py-4 sm:flex sm:max-lg:[@media(max-height:21rem)]:hidden full:flex-row full:gap-2 full:py-2.5 full:pr-1 full:pl-4">
        <Logo className="lg:[@media(max-height:22rem)]:hidden full:[@media(max-height:22rem)]:block" />
        <span className="hidden min-w-0 flex-1 text-sm font-bold whitespace-nowrap full:block">Change Detector</span>
        <Button
          variant="ghost"
          size="icon"
          aria-label={what}
          title={what}
          aria-expanded={!collapsed}
          onClick={toggle}
          className="-mb-2 hidden text-muted-foreground aria-expanded:bg-transparent aria-expanded:hover:bg-muted lg:inline-flex full:mb-0"
        >
          <PanelLeft className="size-5" aria-hidden="true" />
        </Button>
      </div>
      <ul className="flex max-sm:@max-[14rem]:grid max-sm:@max-[14rem]:grid-cols-2 sm:flex-col sm:gap-1 sm:px-2 sm:[@media(max-height:21rem)]:pt-2">
        {NAVIGATION.map(({ href, label, icon: Icon, moves }) => (
          <li key={href} className="flex-1">
            <Link
              href={href}
              onClick={() => setClicks((before) => ({ ...before, [href]: (before[href] ?? 0) + 1 }))}
              aria-current={isCurrent(href, path) ? "page" : undefined}
              className="flex min-h-14 max-sm:@max-[14rem]:min-h-[44px] flex-col items-center justify-center gap-1 rounded-lg text-xs text-muted-foreground outline-offset-[-2px] hover:text-foreground focus-visible:outline-2 aria-[current=page]:font-semibold aria-[current=page]:text-foreground sm:aria-[current=page]:bg-accent full:min-h-11 full:flex-row full:justify-start full:gap-3 full:px-3 full:text-sm"
            >
              {/* The key makes it a new icon with each click, so that it moves again. */}
              <Icon
                key={clicks[href]}
                data-moves={clicks[href] && moves}
                className="size-5 max-sm:@max-[14rem]:hidden"
                aria-hidden="true"
              />
              {label}
            </Link>
          </li>
        ))}
      </ul>
      {/* In a low window, the entries need the room. It's also in Settings. */}
      <div className="mt-auto hidden border-t p-2 sm:[@media(min-height:33rem)]:block full:[@media(min-height:24rem)]:block">
        <ThemeChoice compact />
      </div>
    </nav>
  );
}
