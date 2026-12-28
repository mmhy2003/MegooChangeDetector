import { NextRequest } from "next/server";
import { expect, test } from "vitest";

import { config, proxy } from "@/proxy";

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

const answer = (headers: Record<string, string>) => proxy(new NextRequest("http://localhost/", { headers })).headers.get("set-cookie");

test("a collapsed menu is remembered for another year", () => {
  expect(answer({ accept: "text/html", cookie: "narrow-menu=1" })).toMatch(/^narrow-menu=1; Path=\/;.* Max-Age=31536000;/);
  expect(answer({ accept: "text/html" })).toBeNull();
  // Such as a refresh, which can answer after the user has expanded the menu.
  expect(answer({ accept: "*/*", cookie: "narrow-menu=1" })).toBeNull();
});
