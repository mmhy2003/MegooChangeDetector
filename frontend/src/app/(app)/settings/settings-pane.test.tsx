import { render, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { SettingsPane } from "@/app/(app)/settings/settings-pane";
import type { SectionName } from "@/lib/settings";

const path = vi.hoisted(() => ({ current: "/settings" }));
const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ usePathname: () => path.current, useRouter: () => ({ refresh }) }));

beforeEach(() => refresh.mockClear());

function show(at: string, needs: SectionName[] = []) {
  path.current = at;
  return render(<SettingsPane needs={needs}>content</SettingsPane>);
}

test("the five sections in order", () => {
  show("/settings");
  const links = within(screen.getByRole("navigation", { name: "Settings" })).getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual(
    ["general", "alerts", "ai", "cloudflare", "account"].map((name) => `/settings/${name}`),
  );
  expect(links[1]).toHaveTextContent(/^Alerts.*App alerts, Telegram$/);
});

test("a section that needs the user says so", () => {
  show("/settings", ["ai"]);
  expect(screen.getByRole("link", { name: /^AI/ })).toHaveAccessibleName(/Needs you$/);
  expect(screen.getAllByText("Needs you")).toHaveLength(1);
});

test("the open section is marked, and its title is the page's", () => {
  show("/settings/ai");
  expect(screen.getByRole("link", { name: /^AI/ })).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("heading", { name: "Settings" }).tagName).toBe("H2");
});

test("at /settings nothing is announced as open, as phones only show the list", () => {
  show("/settings");
  expect(screen.getAllByRole("link").filter((link) => link.hasAttribute("aria-current"))).toEqual([]);
  expect(screen.getByRole("heading", { name: "Settings" }).tagName).toBe("H1");
});

test("going to another section asks again what needs the user", () => {
  const { rerender } = show("/settings/ai");
  expect(refresh).not.toHaveBeenCalled();
  path.current = "/settings/alerts";
  rerender(<SettingsPane needs={[]}>content</SettingsPane>);
  expect(refresh).toHaveBeenCalledTimes(1);
});
