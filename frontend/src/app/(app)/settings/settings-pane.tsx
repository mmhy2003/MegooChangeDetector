"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";

import { PageHeader } from "@/components/page-header";
import { SECTIONS, type SectionName } from "@/lib/settings";
import { cn } from "@/lib/utils";

/** The list of sections, with the open one next to it, or in place of it on a phone. */
export function SettingsPane({ needs, children }: { needs: SectionName[]; children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const open = path !== "/settings";

  // Next.js keeps the list as it is between sections, and it would contradict a section that says all is well again.
  const listedAt = useRef(path);
  useEffect(() => {
    if (listedAt.current === path) return;
    listedAt.current = path;
    router.refresh();
  }, [path, router]);

  return (
    <div className="sm:grid sm:h-dvh sm:grid-cols-[clamp(12rem,30%,18rem)_minmax(0,1fr)] sm:grid-rows-[minmax(0,1fr)]">
      {/* relative: labels for screen readers would otherwise make the page around it taller. */}
      <div className={cn("relative min-w-0 sm:overflow-y-auto sm:border-r", open && "max-sm:hidden")}>
        <PageHeader title="Settings" level={open ? 2 : 1} />
        <nav aria-label="Settings" className="px-4 pb-6 sm:px-2">
          <ul className="max-sm:divide-y max-sm:overflow-hidden max-sm:rounded-xl max-sm:border max-sm:bg-card sm:grid sm:gap-1">
            {SECTIONS.map(({ name, label, about, icon: Icon }) => (
              <li key={name}>
                <Link
                  href={`/settings/${name}`}
                  aria-current={path === `/settings/${name}` ? "page" : undefined}
                  className={cn(
                    "group flex min-h-16 items-center gap-3 px-3 py-2 outline-offset-[-2px] hover:bg-accent focus-visible:outline-2 aria-[current=page]:bg-accent sm:min-h-11 sm:rounded-lg sm:px-4",
                    // Shown beside the list, but not on a phone. So it only looks open, and isn't announced.
                    !open && name === "general" && "sm:bg-accent",
                  )}
                >
                  <Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
                  <span className="min-w-0 flex-1">
                    <span
                      className={cn("block font-medium group-aria-[current=page]:font-semibold", !open && name === "general" && "sm:font-semibold")}
                    >
                      {label}
                    </span>{" "}
                    <span className="block text-sm text-muted-foreground sm:text-xs">{about}</span>
                  </span>{" "}
                  {needs.includes(name) && (
                    // All border, because forced colours leave out backgrounds.
                    <span className="size-2.5 shrink-0 rounded-full border-[5px] border-attention">
                      <span className="sr-only">Needs you</span>
                    </span>
                  )}
                  <ChevronRight className="size-4 shrink-0 text-muted-foreground sm:hidden" aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </div>
      <div className={cn("relative min-w-0 sm:overflow-y-auto", !open && "max-sm:hidden")}>{children}</div>
    </div>
  );
}
