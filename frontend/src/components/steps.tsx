import { stepSentence } from "@/lib/steps";
import type { Step } from "@/lib/types";

/** What gets the page ready before every check. `used` says when each was last needed. */
export function Steps({ steps, used }: { steps: Step[]; used?: (string | null)[] }) {
  return (
    <ol aria-label="Before every check" className="divide-y rounded-lg border bg-card">
      {steps.map((step, i) => (
        <li key={i} className="grid gap-0.5 px-3 py-2 text-sm">
          <span className="font-medium wrap-anywhere" dir="auto">
            {i + 1}. {stepSentence(step)}
          </span>
          {step.do === "tap" && (
            <span className="text-muted-foreground">
              {step.needed ? "Has to be there" : "If it\u2019s there"}
              {used && !step.needed && (used[i] ? `, last needed ${used[i]}` : ", not needed yet")}
            </span>
          )}
        </li>
      ))}
    </ol>
  );
}
