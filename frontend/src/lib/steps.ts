import type { Step } from "@/lib/types";

/** What the user did to get a page ready, in words. */
export function stepSentence(step: Step): string {
  if (step.do === "scroll") return "Scroll to the end";
  const words = step.words || step.label;
  if (step.do === "tap") return words ? `Tap “${words}”` : "Tap a button without a name";
  return words ? `Hide “${words.length > 60 ? `${words.slice(0, 59)}…` : words}”` : "Hide a part without text";
}

/** Whether a check has to load the page completely. Hiding also works without its scripts. */
export const needsScripts = (steps: Step[]) => steps.some((step) => step.do !== "hide");

export const areSame = (a: Step[], b: Step[]) => JSON.stringify(a) === JSON.stringify(b);
