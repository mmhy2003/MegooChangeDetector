import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect, useState } from "react";
import { expect, test } from "vitest";

import { ValueTree } from "@/components/fetching/value-tree";
import { keyOf } from "@/lib/answer";
import type { Answer, Place } from "@/lib/types";

const order = (id: string, state: string): Answer => ({ g: [["id", { n: id }], ["state", state]] });
const SHOP: Answer = { g: [["status", "open"], ["orders", { l: [order("4822", "new"), order("4821", "shipped")], ids: ["id"] }]] };
let chosen: ReadonlySet<string>;

function Tree({ answer = SHOP, search = "", most = 20 }: { answer?: Answer; search?: string; most?: number }) {
  const [keys, setKeys] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => void (chosen = keys));
  const toggle = (place: Place) => setKeys((keys) => (keys.has(keyOf(place)) ? new Set([...keys].filter((key) => key !== keyOf(place))) : new Set([...keys, keyOf(place)])));
  return <ValueTree answer={answer} search={search} chosen={keys} isFull={keys.size >= most} onToggle={toggle} />;
}

const row = (name: string | RegExp) => screen.getByRole("treeitem", { name });
const press = (keys: string) => userEvent.keyboard(keys);

test("each row says what it is", () => {
  render(<Tree />);
  expect(screen.getAllByRole("treeitem").map((row) => row.getAttribute("aria-label"))).toEqual(["Everything, 2 values", "status, open", "orders, list of 2", "1, 2 values", "id, 4822", "state, new", "2, 2 values"]);
  expect(row("state, new")).not.toBeChecked();
  expect(row("state, new")).toHaveAttribute("aria-level", "4");
  expect(row("orders, list of 2")).toHaveAttribute("aria-expanded", "true");
  expect(row("2, 2 values")).toHaveAttribute("aria-expanded", "false");
  expect(row("status, open")).not.toHaveAttribute("aria-expanded");
});

test("a tap ticks a value, and opens a list", async () => {
  render(<Tree />);
  await userEvent.click(row("status, open"));
  expect(row("status, open")).toBeChecked();
  await userEvent.click(row("2, 2 values"));
  expect(row("2, 2 values")).not.toBeChecked();
  await userEvent.click(row("state, shipped"));
  await userEvent.click(row("orders, list of 2").querySelector("[data-tick]")!);
  expect([...chosen]).toEqual(['["status"]', '["orders",1,"state"]', '["orders"]']);
  await userEvent.click(row("status, open"));
  expect(row("status, open")).not.toBeChecked();
});

test("a long value can be read without choosing it", async () => {
  const long = "word ".repeat(30).trim();
  render(<Tree answer={{ g: [["short", "text"], ["long", long]] }} />);
  expect(row("short, text")).not.toHaveAttribute("aria-expanded");
  await userEvent.click(row(`long, ${long}`));
  expect(row(`long, ${long}`)).toHaveAttribute("aria-expanded", "true");
  expect(row(`long, ${long}`)).not.toBeChecked();
  expect(screen.getAllByRole("treeitem")).toHaveLength(3);
  await press(" ");
  expect(row(`long, ${long}`)).toBeChecked();
});

test("the arrow keys walk, open and close", async () => {
  render(<Tree />);
  await userEvent.tab();
  expect(row("Everything, 2 values")).toHaveFocus();
  await press("{ArrowDown}{ArrowDown}{ArrowDown}");
  expect(row("1, 2 values")).toHaveFocus();
  await press("{ArrowRight}");
  expect(row("id, 4822")).toHaveFocus();
  await press("{ArrowLeft}{ArrowLeft}");
  expect(screen.queryByRole("treeitem", { name: "id, 4822" })).toBeNull();
  expect(row("1, 2 values")).toHaveFocus();
  await press("{ArrowLeft}");
  expect(row("orders, list of 2")).toHaveFocus();
  await press("{End}");
  expect(row("2, 2 values")).toHaveFocus();
  await press("{ArrowRight}{ArrowRight}{ArrowDown} ");
  expect([...chosen]).toEqual(['["orders",1,"state"]']);
  await press("{Home}");
  expect(row("Everything, 2 values")).toHaveFocus();
  await userEvent.tab();
  expect(document.body).toHaveFocus(); // one stop for all of it
});

test("a long list shows more, and the focus stays there", async () => {
  render(<Tree answer={{ l: Array.from({ length: 120 }, (_, i) => `Entry ${i}`), ids: [] }} />);
  await userEvent.click(row("Show 50 more of 70"));
  expect(row("51, Entry 50")).toHaveFocus();
  expect(row("Show 20 more of 20")).toBeVisible();
});

test("search shows where it is", async () => {
  const { rerender } = render(<Tree search="shipped" />);
  expect(screen.getAllByRole("treeitem")).toHaveLength(1);
  expect(row("state, shipped, in orders › 2")).toHaveTextContent("orders › 2");
  await userEvent.click(row(/^state/));
  expect([...chosen]).toEqual(['["orders",1,"state"]']);
  rerender(<Tree search="nowhere" />);
  expect(screen.getByRole("status")).toHaveTextContent("Nothing found.");
});

test("no more than 20", async () => {
  render(<Tree most={1} />);
  await userEvent.click(row("status, open"));
  await userEvent.click(row("state, new"));
  expect(row("state, new")).not.toBeChecked();
  expect(row("state, new")).toHaveAttribute("aria-disabled", "true");
  await userEvent.click(row("status, open"));
  expect(chosen.size).toBe(0);
});
