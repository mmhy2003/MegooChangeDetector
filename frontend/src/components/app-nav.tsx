"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Logo } from "@/components/logo";
import { isCurrent, NAVIGATION } from "@/lib/navigation";

/**
 * Tabs at the bottom of a phone, a narrow menu beside an unfolded one, a full menu on a desktop.
 * Only the styling changes, so folding the phone never rebuilds the page and loses typed text.
 *
 * With very large text on a narrow phone, four tabs don't fit next to each other. Then it's two rows of words.
 * In a low window, such as that of a folded phone held sideways, the logo makes room for the last entry.
 */
export function AppNav() {
  const path = usePathname();
  return (
    <nav
      aria-label="Main"
      className="@container fixed inset-x-0 bottom-0 z-10 border-t bg-card pb-[env(safe-area-inset-bottom)] sm:sticky sm:top-0 sm:h-dvh sm:w-20 sm:shrink-0 sm:overflow-y-auto sm:border-t-0 sm:border-r sm:pb-0 lg:w-56"
    >
      <div className="hidden items-center gap-2.5 p-4 sm:flex sm:[@media(max-height:21rem)]:hidden sm:justify-center lg:justify-start">
        <Logo />
        <span className="hidden font-bold lg:inline">Change Detector</span>
      </div>
      <ul className="flex max-sm:@max-[14rem]:grid max-sm:@max-[14rem]:grid-cols-2 sm:flex-col sm:gap-1 sm:px-2 sm:[@media(max-height:21rem)]:pt-2">
        {NAVIGATION.map(({ href, label, icon: Icon }) => (
          <li key={href} className="flex-1">
            <Link
              href={href}
              aria-current={isCurrent(href, path) ? "page" : undefined}
              className="flex min-h-14 max-sm:@max-[14rem]:min-h-[44px] flex-col items-center justify-center gap-1 rounded-lg text-xs text-muted-foreground outline-offset-[-2px] hover:text-foreground focus-visible:outline-2 aria-[current=page]:font-semibold aria-[current=page]:text-foreground sm:aria-[current=page]:bg-accent lg:min-h-11 lg:flex-row lg:justify-start lg:gap-3 lg:px-3 lg:text-sm"
            >
              <Icon className="size-5 max-sm:@max-[14rem]:hidden" aria-hidden="true" />
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
