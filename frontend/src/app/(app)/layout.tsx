import { headers } from "next/headers";
import { redirect } from "next/navigation";

import { AppNav } from "@/components/app-nav";
import { KeepSignedIn } from "@/components/keep-signed-in";
import { accountState } from "@/lib/server-api";

export default async function AppLayout({ children }: LayoutProps<"/">) {
  const state = await accountState();
  if (state === "setup") redirect("/setup");
  if (state === "signed_out") {
    const page = (await headers()).get("x-page") ?? "/";
    redirect(`/sign-in?next=${encodeURIComponent(page)}`);
  }
  return (
    <div className="min-h-dvh sm:flex">
      <a
        href="#content"
        className="sr-only z-20 rounded-lg bg-primary font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:px-4 focus:py-3"
      >
        Skip to content
      </a>
      <AppNav />
      <KeepSignedIn />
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
