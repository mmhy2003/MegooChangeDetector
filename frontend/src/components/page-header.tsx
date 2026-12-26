import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";

/** `back` is the page above this one. `children` are buttons on the right. */
export function PageHeader({ title, back, children }: { title: string; back?: string; children?: ReactNode }) {
  return (
    <header className="flex items-center gap-2.5 px-4 pt-[calc(env(safe-area-inset-top)+1rem)] pb-3 sm:px-6 sm:pt-6">
      {back ? (
        <Button asChild variant="ghost" size="icon" className="-ml-2.5">
          <Link href={back} aria-label="Back">
            <ArrowLeft className="size-5" aria-hidden="true" />
          </Link>
        </Button>
      ) : (
        <Logo className="sm:hidden" />
      )}
      <h1 className="min-w-0 flex-1 text-xl font-bold tracking-tight wrap-anywhere">{title}</h1>
      {children}
    </header>
  );
}
