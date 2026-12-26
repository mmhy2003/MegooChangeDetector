import { expect, test } from "vitest";

import { dayOf, forHowLong, everyText, when } from "@/lib/dates";

const PARIS = "Europe/Paris";
const NOW = new Date("2026-06-10T12:00:00Z"); // 14:00 in Paris

test.each([
  ["2026-06-10T08:42:00Z", "at 10:42"],
  ["2026-06-09T22:30:00Z", "at 00:30"], // today in Paris, yesterday in UTC
  ["2026-06-09T08:42:00Z", "yesterday at 10:42"],
  ["2026-06-11T06:00:00Z", "tomorrow at 08:00"],
  ["2026-06-01T08:42:00Z", "on 1 June at 10:42"],
  ["2025-12-31T08:42:00Z", "on 31 December 2025 at 09:42"],
])("%s is %s", (iso, expected) => {
  expect(when(iso, PARIS, NOW)).toBe(expected);
});

test.each([
  ["2026-06-10T08:42:00Z", "Today"],
  ["2026-06-09T21:59:00Z", "Yesterday"],
  ["2026-06-01T08:42:00Z", "Monday 1 June"],
  ["2025-12-31T08:42:00Z", "Wednesday 31 December 2025"],
])("%s belongs to %s", (iso, expected) => {
  expect(dayOf(iso, PARIS, NOW)).toBe(expected);
});

test.each([
  ["2026-06-10T11:59:30Z", "a moment"],
  ["2026-06-10T11:59:00Z", "1 minute"],
  ["2026-06-10T10:00:00Z", "2 hours"],
  ["2026-06-09T11:00:00Z", "1 day"],
  ["2026-05-29T11:00:00Z", "12 days"],
])("since %s is %s", (iso, expected) => {
  expect(forHowLong(iso, NOW)).toBe(expected);
});

const schedule = { every_minutes: 60, active_from: null, active_to: null, active_days: [] as number[] };

test.each([
  [{}, "every hour"],
  [{ every_minutes: 5 }, "every 5 minutes"],
  [{ every_minutes: 90 }, "every 90 minutes"],
  [{ every_minutes: 1440 }, "every day"],
  [{ every_minutes: 2880 }, "every 2 days"],
  [{ active_from: "08:00", active_to: "18:00" }, "every hour, from 08:00 to 18:00"],
  [{ active_days: [0, 1, 2, 3, 4] }, "every hour, on Mon, Tue, Wed, Thu, Fri"],
])("%j is %s", (change, expected) => {
  expect(everyText({ ...schedule, ...change })).toBe(expected);
});
