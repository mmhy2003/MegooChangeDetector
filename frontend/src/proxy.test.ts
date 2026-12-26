import { expect, test } from "vitest";

import { config } from "@/proxy";

const handled = (path: string) => new RegExp(`^${config.matcher}$`).test(path);

test.each(["/", "/sign-in", "/watches/example.com", "/watches/12"])("%s is a page", (path) => {
  expect(handled(path)).toBe(true);
});

test.each([
  "/_next/static/chunks/a.js",
  "/api/health",
  "/icons/icon-192.png",
  "/sw.js",
  "/offline.html",
  "/manifest.webmanifest",
])("%s isn't", (path) => {
  expect(handled(path)).toBe(false);
});
