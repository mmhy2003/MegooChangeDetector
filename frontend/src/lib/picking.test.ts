import { expect, test } from "vitest";

import { findText, larger, likely, smaller, smallestAt, suggestName } from "@/lib/picking";
import type { PageElement } from "@/lib/types";

const element = (text: string, box: PageElement["box"], parent: number | null = null, more: Partial<PageElement> = {}): PageElement => ({
  selector: text,
  tag: "div",
  text,
  box,
  parent,
  kind: "text",
  label: "",
  front: false,
  number: null,
  ...more,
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

test("a picture says best itself what it is", () => {
  const lamp = { kind: "picture", label: "Desk lamp" } as const;
  const page = [element("x", [0, 0, 9, 9]), element("Winter sale", [0, 0, 9, 9], 0), element("", [0, 9, 9, 9], 0, lamp), element("", [0, 9, 9, 9], 0, { kind: "picture" })];
  expect([suggestName(page, 2), suggestName(page, 3)]).toEqual(["Desk lamp", null]);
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

const NUMBER = { value: "49", other: null, point: null };
const SHOP = [
  element("Home 1 Offers", [0, 0, 1000, 50], null, { tag: "nav", kind: "list" }),
  element("1", [0, 0, 20, 50], 0, { number: NUMBER }),
  element("Shoe €49", [0, 50, 1000, 500], null, { tag: "main" }),
  element("Shoe", [0, 50, 1000, 50], 2, { tag: "h1" }),
  element("", [0, 100, 300, 300], 2, { tag: "a", kind: "picture", label: "A red shoe" }),
  element("", [0, 100, 300, 300], 4, { tag: "img", kind: "picture", label: "A red shoe" }),
  element("", [400, 100, 40, 40], 2, { tag: "svg", kind: "picture" }),
  element("€49", [400, 200, 100, 50], 2, { number: NUMBER }),
  element("€49", [400, 200, 100, 50], 7, { tag: "b", number: NUMBER }),
  element("a b", [0, 600, 1000, 50], null, { tag: "ul", kind: "list" }),
];

test("likely parts are numbers, pictures, headings and lists, without menus and doubles", () => {
  expect(likely(SHOP)).toEqual([3, 4, 7, 9]);
  const price = [element("Price: €49", [0, 0, 200, 50], null, { number: NUMBER }), element("€49", [80, 0, 100, 50], 0, { number: NUMBER })];
  expect(likely(price)).toEqual([1]); // not the words around it as well
  const many = Array.from({ length: 50 }, (_, i) => element(`${i}`, [0, i * 20, 50, 20], null, { number: NUMBER }));
  expect(likely(many)).toHaveLength(30);
});

test("finds pictures by their description", () => {
  expect(findText(SHOP, "RED shoe")).toEqual([5]);
});

test("what lies in front is found first", () => {
  const popup = [element("Sign up", [0, 0, 800, 800], null, { front: true }), element("No thanks", [100, 100, 200, 50], 0, { front: true })];
  const page = [...PAGE, ...popup.map((e) => ({ ...e, parent: e.parent === null ? null : e.parent + PAGE.length }))];
  expect(smallestAt(page, 250, 125)).toBe(PAGE.length + 1);
  expect(smallestAt(page, 250, 210)).toBe(PAGE.length); // and not the small text behind it
  expect(smallestAt(page, 900, 210)).toBe(4);
});
