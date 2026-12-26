import { expect, test } from "vitest";

import { newPart } from "@/lib/description";

test.each([
  ["Date: 14 January → 2 February", ["Date: 14 January → ", "2 February", ""]],
  ["Date: 1 → 2 and 2 more", ["Date: 1 → ", "2", " and 2 more"]],
  ["Route: A → B → C", ["Route: A → B → ", "C", ""]],
  ["Banner appeared: “On hold”", ["Banner appeared: “", "On hold", "”"]],
  ["Banner is gone", ["Banner is gone", "", ""]],
  ["List changed: 2 added", ["List changed: 2 added", "", ""]],
])("the new part of %s", (description, expected) => {
  expect(newPart(description)).toEqual(expected);
});
