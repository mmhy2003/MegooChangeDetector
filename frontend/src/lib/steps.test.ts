import { expect, test } from "vitest";

import { areSame, needsScripts, stepSentence } from "@/lib/steps";
import type { Step } from "@/lib/types";

const step = (what: Partial<Step>): Step => ({ do: "tap", words: "", label: "", ...what }) as Step;

test.each([
  [step({ words: "No thanks" }), "Tap “No thanks”"],
  [step({ label: "Close" }), "Tap “Close”"],
  [step({}), "Tap a button without a name"],
  [step({ do: "scroll" }), "Scroll to the end"],
  [step({ do: "hide", words: "10% off" }), "Hide “10% off”"],
  [step({ do: "hide", words: "x".repeat(80) }), `Hide “${"x".repeat(59)}…”`],
  [step({ do: "hide" }), "Hide a part without text"],
])("sentences", (what, expected) => {
  expect(stepSentence(what)).toBe(expected);
});

test("hiding alone needs no scripts", () => {
  expect(needsScripts([step({ do: "hide" })])).toBe(false);
  expect(needsScripts([step({ do: "hide" }), step({ do: "scroll" })])).toBe(true);
  expect([areSame([], []), areSame([step({ needed: true })], [step({ needed: false })])]).toEqual([true, false]);
});
