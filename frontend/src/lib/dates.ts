import type { Watch } from "@/lib/types";

/** Dates in words, in the account's time zone. */

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

const format = (date: Date, timeZone: string, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { timeZone, ...options }).format(date);

/** Midnight UTC of the day it is there. Only good for comparing days. */
function calendarDay(date: Date, timeZone: string): number {
  return Date.parse(new Intl.DateTimeFormat("en-CA", { timeZone, dateStyle: "short" }).format(date));
}

function daysAgo(date: Date, timeZone: string, now: Date): number {
  return Math.round((calendarDay(now, timeZone) - calendarDay(date, timeZone)) / DAY);
}

function fullDate(date: Date, timeZone: string, now: Date, weekday?: "long"): string {
  const year = (d: Date) => format(d, timeZone, { year: "numeric" });
  const text = format(date, timeZone, { day: "numeric", month: "long" });
  const withDay = weekday ? `${format(date, timeZone, { weekday })} ${text}` : text;
  return year(date) === year(now) ? withDay : `${withDay} ${year(date)}`;
}

/** "at 10:42", "yesterday at 10:42", "on 1 June at 10:42" */
export function when(iso: string, timeZone: string, now = new Date()): string {
  const date = new Date(iso);
  const time = `at ${format(date, timeZone, { hour: "2-digit", minute: "2-digit" })}`;
  const days = daysAgo(date, timeZone, now);
  if (days === 0) return time;
  if (days === 1) return `yesterday ${time}`;
  if (days === -1) return `tomorrow ${time}`;
  return `on ${fullDate(date, timeZone, now)} ${time}`;
}

/** "Today", "Yesterday", "Monday 1 June" */
export function dayOf(iso: string, timeZone: string, now = new Date()): string {
  const date = new Date(iso);
  const days = daysAgo(date, timeZone, now);
  return days === 0 ? "Today" : days === 1 ? "Yesterday" : fullDate(date, timeZone, now, "long");
}

export const timeOf = (iso: string, timeZone: string) =>
  format(new Date(iso), timeZone, { hour: "2-digit", minute: "2-digit" });

const amount = (n: number, unit: string) => `${n} ${unit}${n === 1 ? "" : "s"}`;

/** "12 days" */
export function forHowLong(iso: string, now = new Date()): string {
  const passed = now.getTime() - Date.parse(iso);
  if (passed >= DAY) return amount(Math.floor(passed / DAY), "day");
  if (passed >= HOUR) return amount(Math.floor(passed / HOUR), "hour");
  if (passed >= MINUTE) return amount(Math.floor(passed / MINUTE), "minute");
  return "a moment";
}

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** "every hour, from 08:00 to 18:00, on Mon, Tue" */
export function everyText(watch: Pick<Watch, "every_minutes" | "active_from" | "active_to" | "active_days">): string {
  const { every_minutes: minutes, active_from, active_to, active_days } = watch;
  const [n, unit] =
    minutes % 1440 === 0 ? [minutes / 1440, "day"] : minutes % 60 === 0 ? [minutes / 60, "hour"] : [minutes, "minute"];
  const parts = [n === 1 ? `every ${unit}` : `every ${n} ${unit}s`];
  if (active_from && active_to) parts.push(`from ${active_from} to ${active_to}`);
  if (active_days.length) parts.push(`on ${active_days.map((day) => DAYS[day]).join(", ")}`);
  return parts.join(", ");
}
