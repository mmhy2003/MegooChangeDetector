import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type Props = {
  title: ReactNode;
  back?: string; // the page above this one
  backOnlyOnPhones?: boolean; // on wider screens, it's shown next to this one
  level?: 1 | 2;
  children?: ReactNode; // buttons on the right
};

export function PageHeader({ title, back, backOnlyOnPhones, level = 1, children }: Props) {
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <header className="flex flex-wrap items-center gap-x-2.5 px-4 pt-[calc(env(safe-area-inset-top)+1rem)] pb-3 sm:px-6 sm:pt-6">
      {back ? (
        <Button asChild variant="ghost" size="icon" className={cn("-ml-2.5", backOnlyOnPhones && "sm:hidden")}>
          <Link href={back} aria-label="Back">
            <ArrowLeft className="size-5" aria-hidden="true" />
          </Link>
        </Button>
      ) : (
        <Logo className="sm:hidden" />
      )}
      <Heading tabIndex={-1} className="outline-none min-w-0 flex-[1_1_5.5rem] text-xl font-bold tracking-tight wrap-anywhere" dir="auto">
        {title}
      </Heading>
      {children}
    </header>
  );
}
