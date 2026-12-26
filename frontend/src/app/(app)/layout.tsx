import { AppNav } from "@/components/app-nav";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="min-h-dvh sm:flex">
      <a
        href="#content"
        className="sr-only z-20 rounded-lg bg-primary px-4 py-3 font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>
      <AppNav />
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
