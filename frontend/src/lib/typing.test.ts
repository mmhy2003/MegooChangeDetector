import { expect, test } from "vitest";

import { hostOf, typed } from "@/lib/typing";

// Phone keyboards rewrite whole words, so only the difference between before and after can be trusted.
test.each([
  [" ", " a", { backspaces: 0, text: "a" }],
  [" helo", " hello", { backspaces: 1, text: "lo" }],
  [" hello", " hell", { backspaces: 1, text: "" }],
  [" teh", " the ", { backspaces: 2, text: "he " }], // corrected by the keyboard
  [" ", "", { backspaces: 1, text: "" }], // the space is there so that there is something to delete
  [" abc", "x", { backspaces: 4, text: "x" }],
  [" a", " a👍", { backspaces: 0, text: "👍" }],
  [" a👍", " a👎", { backspaces: 1, text: "👎" }], // one key, although it's two units
  [" same", " same", { backspaces: 0, text: "" }],
])("from %j to %j", (before, now, expected) => {
  expect(typed(before, now)).toEqual(expected);
});

test.each([
  ["https://shop.example.com/login?a=1", ["https://", "shop.example.com", "/login?a=1"]],
  ["http://nas:8080/", ["http://", "nas:8080", "/"]],
  ["about:blank", ["", "", "about:blank"]],
])("the host of %s stands out", (url, parts) => {
  expect(hostOf(url)).toEqual(parts);
});
