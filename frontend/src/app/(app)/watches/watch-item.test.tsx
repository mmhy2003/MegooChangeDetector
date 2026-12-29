import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";

import { WatchItem } from "@/app/(app)/watches/watch-item";
import type { Clock, Watch } from "@/lib/types";

const NOW = new Date("2026-06-10T12:00:00Z"); // 14:00 in Paris
const GONE = { code: "page_gone", title: "The page is gone", advice: "", since: "2026-06-10T08:42:00Z", failures: 1 };

const CLOCK: Clock = { timezone: "Europe/Paris", time_format: "24h" };

const watch = (more: object) =>
  ({
    id: "1",
    name: "Order 4821",
    created_at: "2026-05-29T12:00:00Z",
    areas: [{ name: "State", now: "Shipped", show_as: "text", address: null, picture_id: null }],
    login: null,
    paused: false,
    checking: false,
    problem: null,
    last_change: null,
    last_checked_at: "2026-06-10T08:42:00Z",
    ...more,
  }) as unknown as Watch;

test.each([
  ["today", {}, "No change for 12 days", "Checked at 10:42"],
  ["yesterday", { last_checked_at: "2026-06-09T08:42:00Z" }, "No change for 12 days", "Checked yesterday at 10:42"],
  ["being checked", { checking: true }, "Checking now…", "Checked at 10:42"],
  ["paused", { paused: true, last_checked_at: "2026-06-03T08:42:00Z" }, "Paused", "Checked on 3 June at 10:42"],
  ["signed out", { login: { id: "2", name: "Portal", state: "signed_out" } }, "Waits for you to sign in to Portal", "Checked at 10:42"],
  ["with a problem", { problem: GONE }, "The page is gone", "Checked at 10:42"],
  ["never", { last_checked_at: null }, "No change for 12 days", "Not checked yet"],
])("a card says when the watch was last checked: %s", (_, more, happening, checked) => {
  render(<WatchItem watch={watch(more)} clock={CLOCK} now={NOW} />);
  expect(screen.getByText(happening)).toBeVisible();
  expect(screen.getByText(checked)).toBeVisible();
});

test("also while selecting, without becoming part of the checkbox's name", () => {
  render(<WatchItem watch={watch({})} clock={CLOCK} now={NOW} selection={{ selected: false, onChange: () => {} }} />);
  expect(screen.getByText("Checked at 10:42")).toBeVisible();
  expect(screen.getByRole("checkbox", { name: "Order 4821" })).toBeVisible();
});

test("with AM and PM", () => {
  render(<WatchItem watch={watch({})} clock={{ ...CLOCK, time_format: "12h" }} now={NOW} />);
  expect(screen.getByText("Checked at 10:42 AM")).toBeVisible();
});

const AVATAR = { name: "Avatar", now: "Looks the same", show_as: "picture", address: "https://a.example/a.jpg", picture_id: "p" };

test("a picture of an API is shown in place of the text", () => {
  render(<WatchItem watch={watch({ areas: [AVATAR] })} clock={CLOCK} now={NOW} />);
  expect(screen.getByRole("img", { name: "Avatar" })).toHaveAttribute("src", "/api/pictures/p");
  expect(screen.queryByText("Looks the same")).toBeNull();
});

test("one that has changed, too", () => {
  const change = { id: "c", found_at: "2026-06-10T08:42:00Z", read: false, before: null, after: "Avatar is different", picture_id: "new" };
  render(<WatchItem watch={watch({ last_change: change })} clock={CLOCK} now={NOW} />);
  expect(screen.getByRole("img", { name: "Avatar is different" })).toHaveAttribute("src", "/api/pictures/new");
});

test("without a picture at the moment", () => {
  for (const [area, text] of [[{ ...AVATAR, address: null }, "Empty now"], [{ ...AVATAR, address: null, picture_id: null, now: null }, "…"]] as const) {
    const { unmount } = render(<WatchItem watch={watch({ areas: [area] })} clock={CLOCK} now={NOW} />);
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText(text)).toBeVisible();
    unmount();
  }
});
