import type { Clock, Watch } from "@/lib/types";

/** Dates and times in words, in the account's time zone and format. */

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

const format = (date: Date, timeZone: string, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { timeZone, ...options }).format(date);

/** "16:30" or "4:30 PM". Everything that writes a time does it here. */
function writeTime(date: Date, timeZone: string, by: Clock["time_format"]): string {
  if (by === "24h") return format(date, timeZone, { hour: "2-digit", minute: "2-digit" });
  const time = new Intl.DateTimeFormat("en-US", { timeZone, hour: "numeric", minute: "2-digit", hour12: true }).format(date);
  // Servers and browsers don't agree on the kind of space. With this one, PM never stands alone on the next line.
  return time.replace(/\s/g, "\u00a0");
}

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
export function when(iso: string, clock: Clock, now = new Date()): string {
  const date = new Date(iso);
  const { timezone: timeZone } = clock;
  const time = `at ${timeOf(iso, clock)}`;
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

export const timeOf = (iso: string, { timezone, time_format }: Clock) => writeTime(new Date(iso), timezone, time_format);

/** Of a time of day, such as "18:00". It has no date and no time zone. */
const hourOf = (time: string, { time_format }: Clock) => writeTime(new Date(`2000-01-01T${time}:00Z`), "UTC", time_format);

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
export function everyText(watch: Pick<Watch, "every_minutes" | "active_from" | "active_to" | "active_days">, clock: Clock): string {
  const { every_minutes: minutes, active_from, active_to, active_days } = watch;
  const [n, unit] =
    minutes % 1440 === 0 ? [minutes / 1440, "day"] : minutes % 60 === 0 ? [minutes / 60, "hour"] : [minutes, "minute"];
  const parts = [n === 1 ? `every ${unit}` : `every ${n} ${unit}s`];
  if (active_from && active_to) parts.push(`from ${hourOf(active_from, clock)} to ${hourOf(active_to, clock)}`);
  if (active_days.length) parts.push(`on ${active_days.map((day) => DAYS[day]).join(", ")}`);
  return parts.join(", ");
}
