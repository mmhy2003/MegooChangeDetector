import { cookies } from "next/headers";

import { AppNav } from "@/components/app-nav";
import { FocusHeading } from "@/components/focus-heading";
import { KeepAlerts } from "@/components/keep-alerts";
import { KeepSignedIn } from "@/components/keep-signed-in";
import { LiveUpdates } from "@/components/live-updates";
import { NARROW_MENU } from "@/lib/narrow-menu";
import { requireSignedIn } from "@/lib/server-api";

export default async function AppLayout({ children }: LayoutProps<"/">) {
  await requireSignedIn(); // so that the menu isn't drawn first
  return (
    <div className="min-h-dvh sm:flex">
      <a
        href="#content"
        className="sr-only z-20 rounded-lg bg-primary font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:px-4 focus:py-3"
      >
        Skip to content
      </a>
      <AppNav narrow={(await cookies()).has(NARROW_MENU)} />
      <KeepSignedIn />
      <KeepAlerts />
      <LiveUpdates />
      <FocusHeading />
      <main
        id="content"
        tabIndex={-1}
        className="min-w-0 flex-1 pb-[calc(env(safe-area-inset-bottom)+4.5rem)] outline-none sm:pb-0"
      >
        {children}
      </main>
    </div>
  );
}
