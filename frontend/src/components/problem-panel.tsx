import type { ReactNode } from "react";

import { when } from "@/lib/dates";
import type { Problem } from "@/lib/types";

/** Something that needs the user. `children` are what can be done about it. */
type Props = { problem: Problem; about?: string; timezone: string; children?: ReactNode };

export function ProblemPanel({ problem, about, timezone, children }: Props) {
  return (
    <div className="grid gap-1 rounded-xl bg-attention-surface p-3 text-attention-surface-foreground">
      {about && <p className="line-clamp-2 text-sm wrap-anywhere">{about}</p>}
      <p className="font-semibold wrap-anywhere">{problem.title}</p>
      <p className="text-sm">{problem.advice}</p>
      {problem.since && <p className="text-sm">Since {when(problem.since, timezone).replace(/^(at|on) /, "")}.</p>}
      {children && <div className="mt-2 grid empty:hidden sm:justify-items-start">{children}</div>}
    </div>
  );
}
