import { expect, test } from "vitest";

import { findText, larger, smaller, smallestAt, suggestName } from "@/lib/picking";
import type { PageElement } from "@/lib/types";

const element = (text: string, box: PageElement["box"], parent: number | null = null): PageElement => ({
  selector: text,
  text,
  box,
  parent,
});

//  0 page
//  ├ 1 heading "Order 4821"
//  ├ 2 row "Delivery date: 14 January" ─ 3 "14 January"
//  └ 4 row "Status Confirmed" ─ 5 "Status", 6 "Confirmed"
const PAGE = [
  element("Order 4821 Delivery date: 14 January Status Confirmed", [0, 0, 1000, 300]),
  element("Order 4821", [0, 0, 1000, 50], 0),
  element("Delivery date: 14 January", [0, 100, 1000, 50], 0),
  element("14 January", [200, 100, 100, 50], 2),
  element("Status Confirmed", [0, 200, 1000, 50], 0),
  element("Status", [0, 200, 100, 50], 4),
  element("Confirmed", [200, 200, 100, 50], 4),
];

test.each([
  [250, 125, 3],
  [600, 125, 2],
  [600, 175, 0],
  [250, 210, 6],
])("at %d, %d the smallest element is picked", (x, y, expected) => {
  expect(smallestAt(PAGE, x, y)).toBe(expected);
});

test("nothing is picked outside the page", () => {
  expect(smallestAt(PAGE, 600, 900)).toBeNull();
});

test("larger, and back to where it was tapped", () => {
  expect(larger(PAGE, 3)).toBe(2);
  expect(larger(PAGE, 2)).toBe(0);
  expect(larger(PAGE, 0)).toBeNull();
  expect(smaller(PAGE, 0, 3)).toBe(2);
  expect(smaller(PAGE, 2, 3)).toBe(3);
  expect(smaller(PAGE, 3, 3)).toBeNull();
});

test("larger skips elements that look the same", () => {
  const wrapped = [element("a b", [0, 0, 100, 100]), element("a", [0, 0, 50, 50], 0), element("a", [0, 0, 50, 50], 1)];
  expect(larger(wrapped, 2)).toBe(0);
  expect(smaller(wrapped, 0, 2)).toBe(2);
});

test.each([
  [3, "Delivery date"], // the text in front of it, in the same element
  [6, "Status"], // the element in front of it
  [2, "Order 4821"], // the heading above it
  [1, null],
])("the suggested name of %d is %s", (index, expected) => {
  expect(suggestName(PAGE, index)).toBe(expected);
});

test("long texts aren't names", () => {
  const long = [element("x", [0, 0, 9, 9]), element("word ".repeat(20), [0, 0, 9, 9], 0), element("14", [0, 9, 9, 9], 0)];
  expect(suggestName(long, 2)).toBeNull();
});

test("finding text gives the smallest elements with it", () => {
  expect(findText(PAGE, "january")).toEqual([3]);
  expect(findText(PAGE, " STATUS ")).toEqual([5]);
  expect(findText(PAGE, "4")).toEqual([1, 3]);
  expect(findText(PAGE, "")).toEqual([]);
  expect(findText(PAGE, "nothing like it")).toEqual([]);
});

test("finding text ignores accents and Arabic vowel signs", () => {
  const page = [element("Réservé", [0, 0, 9, 9]), element("مُؤَكَّد", [0, 9, 9, 9])];
  expect(findText(page, "reserve")).toEqual([0]);
  expect(findText(page, "مؤكد")).toEqual([1]);
});
