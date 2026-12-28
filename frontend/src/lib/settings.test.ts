import { expect, test } from "vitest";

import { needsUser } from "@/lib/settings";

const fine = { ready: true, on: true, used: true, problem: null };
const broken = { ...fine, problem: "The push service refuses alerts." };
const nothing = { channels: { push: fine, telegram: fine }, aiProblems: [], cloudflare: { state: "ready" } as const };

test("nothing needs the user", () => expect(needsUser(nothing)).toEqual([]));

test.each([
  ["app alerts", { channels: { push: broken, telegram: fine } }, ["alerts"]],
  ["Telegram", { channels: { push: fine, telegram: broken } }, ["alerts"]],
  ["an AI model", { aiProblems: ["The key isn't accepted."] }, ["ai"]],
  ["FlareSolverr", { cloudflare: { state: "not_answering" } as const }, ["cloudflare"]],
])("%s has a problem", (_, found, needs) => expect(needsUser({ ...nothing, ...found })).toEqual(needs));

test("alerts that nobody uses, and FlareSolverr that's off, don't need the user", () => {
  const unused = { push: { ...broken, on: false, used: false }, telegram: fine };
  expect(needsUser({ ...nothing, channels: unused, cloudflare: { state: "off" } })).toEqual([]);
});

test("signed out just now", () => expect(needsUser({ channels: null, aiProblems: null, cloudflare: null })).toEqual([]));
