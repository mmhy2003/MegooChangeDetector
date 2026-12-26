import type { ReactNode } from "react";

import { when } from "@/lib/dates";
import type { Problem } from "@/lib/types";

/** Something that needs the user. `children` are what can be done about it. */
export function ProblemPanel({ problem, timezone, children }: { problem: Problem; timezone: string; children?: ReactNode }) {
  return (
    <div className="grid gap-1 rounded-xl bg-attention-surface p-3 text-attention-surface-foreground">
      <p className="font-semibold wrap-anywhere">{problem.title}</p>
      <p className="text-sm">{problem.advice}</p>
      {problem.since && <p className="text-sm">Since {when(problem.since, timezone).replace(/^(at|on) /, "")}.</p>}
      {children && <div className="mt-2 grid sm:justify-items-start">{children}</div>}
    </div>
  );
}
