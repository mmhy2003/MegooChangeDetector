import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import { AppNav } from "@/components/app-nav";

const path = vi.hoisted(() => ({ current: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => path.current }));

function currentPlace(at: string) {
  path.current = at;
  const { unmount } = render(<AppNav />);
  const current = screen
    .getAllByRole("link")
    .filter((link) => link.getAttribute("aria-current") === "page")
    .map((link) => link.textContent);
  unmount();
  return current;
}

test("navigation has the four places in order", () => {
  render(<AppNav />);
  const places = screen.getAllByRole("link").map((link) => [link.textContent, link.getAttribute("href")]);
  expect(places).toEqual([
    ["Changes", "/"],
    ["Watches", "/watches"],
    ["Logins", "/logins"],
    ["Settings", "/settings"],
  ]);
});

test.each([
  ["/", "Changes"],
  ["/changes/12", "Changes"],
  ["/watches", "Watches"],
  ["/watches/12", "Watches"],
  ["/settings", "Settings"],
])("at %s, only %s is marked as current", (at, label) => {
  expect(currentPlace(at)).toEqual([label]);
});

test("an address that only starts the same isn't marked", () => {
  expect(currentPlace("/watches-archive")).toEqual([]);
});
