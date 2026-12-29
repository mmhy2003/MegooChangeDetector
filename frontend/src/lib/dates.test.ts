import { expect, test } from "vitest";

import { dayOf, forHowLong, everyText, timeOf, when } from "@/lib/dates";
import type { Clock } from "@/lib/types";

const PARIS = "Europe/Paris";
const BY_24: Clock = { timezone: PARIS, time_format: "24h" };
const BY_12: Clock = { timezone: PARIS, time_format: "12h" };
const spaced = (text: string) => text.replace(/ ([AP]M)/g, "\u00a0$1"); // it stays on one line
const NOW = new Date("2026-06-10T12:00:00Z"); // 14:00 in Paris

test.each([
  ["2026-06-10T08:42:00Z", "at 10:42"],
  ["2026-06-09T22:30:00Z", "at 00:30"], // today in Paris, yesterday in UTC
  ["2026-06-09T08:42:00Z", "yesterday at 10:42"],
  ["2026-06-11T06:00:00Z", "tomorrow at 08:00"],
  ["2026-06-01T08:42:00Z", "on 1 June at 10:42"],
  ["2025-12-31T08:42:00Z", "on 31 December 2025 at 09:42"],
])("%s is %s", (iso, expected) => {
  expect(when(iso, BY_24, NOW)).toBe(expected);
});

test.each([
  ["2026-06-10T08:42:00Z", "at 10:42 AM"],
  ["2026-06-10T14:30:00Z", "at 4:30 PM"],
  ["2026-06-09T22:05:00Z", "at 12:05 AM"], // today in Paris
  ["2026-06-10T10:00:00Z", "at 12:00 PM"],
  ["2026-06-01T08:42:00Z", "on 1 June at 10:42 AM"],
])("%s is %s with AM and PM", (iso, expected) => {
  expect(when(iso, BY_12, NOW)).toBe(spaced(expected));
});

test("a time by itself", () => {
  expect(timeOf("2026-06-10T14:30:00Z", BY_24)).toBe("16:30");
  expect(timeOf("2026-06-10T14:30:00Z", BY_12)).toBe("4:30\u00a0PM");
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
  expect(everyText({ ...schedule, ...change }, BY_24)).toBe(expected);
});

test("the hours of a schedule have no time zone", () => {
  const hours = (active_from: string, active_to: string, clock: Clock) => everyText({ ...schedule, active_from, active_to }, clock);
  expect(hours("08:00", "18:00", BY_12)).toBe(spaced("every hour, from 8:00 AM to 6:00 PM"));
  expect(hours("00:00", "12:00", { timezone: "Asia/Tokyo", time_format: "12h" })).toBe(spaced("every hour, from 12:00 AM to 12:00 PM"));
  expect(hours("00:00", "23:59", { timezone: "Asia/Tokyo", time_format: "24h" })).toBe("every hour, from 00:00 to 23:59");
});
