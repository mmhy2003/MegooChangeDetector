import { expect, test } from "vitest";

import { safeNext } from "@/lib/next-page";

test.each(["/settings", "/watches/12?tab=history#top", "/"])("%s is followed", (next) => {
  expect(safeNext(next)).toBe(next);
});

test.each([
  undefined,
  "",
  "settings",
  "https://evil.example",
  "//evil.example",
  "/\\evil.example",
  "/\t/evil.example",
  "\\\\evil.example",
  "javascript:alert(1)",
  // The dots disappear when an address is read, which leaves "//evil.example".
  "/.//evil.example",
  "/..//evil.example",
  "/a/..//evil.example",
  "/./\\evil.example",
  "/sign-in?next=/sign-in",
  "/setup",
])("%j leads home", (next) => {
  expect(safeNext(next)).toBe("/");
});
