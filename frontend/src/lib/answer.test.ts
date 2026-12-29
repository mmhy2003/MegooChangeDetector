import { describe, expect, test } from "vitest";

import { at, isGroup, kindOf, nameFor, openAtFirst, pathTo, placeOf, rows, rulesFor, search, sentenceFor, shortly, waysTo, wordsOf } from "@/lib/answer";
import type { Answer, Place } from "@/lib/types";

const n = (n: string) => ({ n });
const line = (sku: string, left: string): Answer => ({ g: [["sku", sku], ["left", n(left)]] });
const order = (id: string, state: string, lines: Answer[] = []): Answer => ({ g: [["id", n(id)], ["state", state], ["lines", { l: lines, ids: lines.length ? ["sku"] : [] }]] });
const SHOP: Answer = {
  g: [
    ["10", "ten"],
    ["2", { t: "79,90 €", number: { value: "79.90", other: null, point: "," } }],
    ["__proto__", true],
    ["orders", { l: [order("9007199254740993", "new", [line("a", "1"), line("b", "2")]), order("4821", "shipped")], ids: ["id"] }],
    ["tags", { l: ["red", "Grün"], ids: [] }],
    ["none", null],
  ],
};
const shown = (answer: Answer, opened = openAtFirst(answer), more = new Map<string, number>()) =>
  rows(answer, opened, more).map((row) => ("more" in row ? `${row.level} … ${row.more}` : `${row.level} ${row.label}: ${shortly(row.value)}`));

test("the first level is open, and the first entry of each list", () => {
  expect(shown(SHOP)).toEqual([
    "0 Everything: 6 values",
    "1 10: ten",
    "1 2: 79,90 €",
    "1 __proto__: true",
    "1 orders: list of 2",
    "2 1: 3 values",
    "3 id: 9007199254740993",
    "3 state: new",
    "3 lines: list of 2",
    "2 2: 3 values",
    "1 tags: list of 2",
    "2 1: red",
    "2 2: Grün",
    "1 none: Empty now",
  ]);
  expect(shown({ l: [order("1", "new")], ids: [] })).toEqual(["0 Everything: list of 1", "1 1: 3 values", "2 id: 1", "2 state: new", "2 lines: Empty list"]);
  expect(shown("only this")).toEqual(["0 Everything: only this"]);
});

test("a long list shows 50 more each time", () => {
  const long: Answer = { l: Array.from({ length: 120 }, (_, i) => n(String(i))), ids: [] };
  expect(shown(long).slice(-2)).toEqual(["1 50: 49", "1 … 70"]);
  expect(shown(long, openAtFirst(long), new Map([["[]", 100]])).slice(-1)).toEqual(["1 … 20"]);
  expect(shown(long, openAtFirst(long), new Map([["[]", 150]]))).toHaveLength(121);
});

test("a path finds its entries by their id", () => {
  const cases: [Place, object[], string][] = [
    [[], [], "Everything"],
    [["10"], [{ name: "10" }], "10"],
    [["orders", 1, "state"], [{ name: "orders" }, { by: "id", is: "4821" }, { name: "state" }], "orders 4821, state"],
    [["orders", 0], [{ name: "orders" }, { by: "id", is: "9007199254740993" }], "orders 9007199254740993"],
    [["orders", 0, "lines", 1, "left"], [{ name: "orders" }, { by: "id", is: "9007199254740993" }, { name: "lines" }, { by: "sku", is: "b" }, { name: "left" }], "lines b, left"],
    [["tags", 1], [{ name: "tags" }, { at: 1 }], "tags 2"],
  ];
  for (const [place, path, name] of cases) {
    expect(pathTo(SHOP, place)).toEqual(path);
    expect(nameFor(pathTo(SHOP, place))).toBe(name);
    expect(placeOf(SHOP, pathTo(SHOP, place))).toEqual(place);
  }
  expect(nameFor([{ by: "id", is: "1" }])).toBe("Entry 1");
  expect(nameFor([{ at: 0 }, { name: "a" }])).toBe("Entry 1, a");
  expect(nameFor([{ name: "x".repeat(300) }])).toHaveLength(100);
});

test("what isn't there has no place", () => {
  for (const path of [[{ name: "gone" }], [{ name: "orders" }, { by: "id", is: "1" }], [{ name: "orders" }, { at: 2 }], [{ name: "10" }, { name: "x" }], [{ at: 0 }]]) {
    expect(placeOf(SHOP, path)).toBeNull();
  }
  const twice: Answer = { l: [{ g: [["id", "1"]] }, { g: [["id", "1"]] }], ids: [] };
  expect(placeOf(twice, [{ by: "id", is: "1" }])).toBeNull();
});

test("the ways to find an entry", () => {
  const ways = waysTo(SHOP, ["orders", 0, "lines", 1, "left"], pathTo(SHOP, ["orders", 0, "lines", 1, "left"]));
  expect(ways.map(({ step, list, ways }) => [step, list, ways.map(sentenceFor)])).toEqual([
    [1, "orders", ["The one with id 9007199254740993, wherever it is", "Always the first one"]],
    [3, "lines", ["The one with sku b, wherever it is", "Always number 2"]],
  ]);
  expect(waysTo(SHOP, ["10"], [{ name: "10" }])).toEqual([]);
  expect(waysTo({ l: ["a"], ids: [] }, [0], [{ at: 0 }])[0].list).toBe("the list");
});

test("a way that was chosen another time stays among them", () => {
  const path = [{ name: "orders" }, { by: "state", is: "new" }, { name: "id" }];
  const [{ ways }] = waysTo(SHOP, ["orders", 0, "id"], path);
  expect(ways.map(sentenceFor)[0]).toBe("The one with state new, wherever it is");
  expect(ways).toHaveLength(3);
});

test("search looks at names and values", () => {
  const found = (text: string) => search(SHOP, text).places.map((place) => place.join("."));
  expect(found("4821")).toEqual(["orders.1.id"]);
  expect(found("SHIP")).toEqual(["orders.1.state"]);
  expect(found("grun")).toEqual(["tags.1"]);
  expect(found("sku")).toEqual(["orders.0.lines.0.sku", "orders.0.lines.1.sku"]);
  expect(found("orders")).toEqual(["orders"]);
  expect(found("nothing")).toEqual([]);
  expect(found("  ")).toEqual([]);
});

test("each kind of value has its rules, the usual one first", () => {
  const offered = (value: Answer) => rulesFor(kindOf(value)).map((rule) => wordsOf(rule, kindOf(value)));
  const text = ["the text changes", "it contains", "it no longer contains", "it disappears or comes back"];
  const number = ["the number changes", "it falls below", "it rises above", "it disappears or comes back"];
  const both = ["it changes", "it falls below", "it rises above", "it contains", "it no longer contains", "it disappears or comes back"];
  expect(offered("open")).toEqual(text);
  expect(offered(n("5"))).toEqual(number);
  expect(offered({ t: "5 €", number: { value: "5", other: null, point: null } })).toEqual(both);
  expect(offered(null)).toEqual(both);
  expect(offered("")).toEqual(both);
  expect(offered(false)).toEqual(["it changes", "it becomes true", "it becomes false", "it disappears or comes back"]);
  expect(offered({ l: [], ids: [] })).toEqual(["something new is added", "a word appears in it", "anything in it changes", "it disappears or comes back"]);
  expect(offered({ g: [] })).toEqual(["anything in it changes", "it contains", "it no longer contains", "it disappears or comes back"]);
});

test("values in a few words", () => {
  expect([{ l: [], ids: [] }, { g: [] }, { g: [["a", ""]] }, "", null, false].map((value) => shortly(value as Answer))).toEqual(["Empty list", "Empty", "1 value", "Empty now", "Empty now", "false"]);
  expect(isGroup(at(SHOP, ["orders", 1]))).toBe(true);
});

describe("5,000 entries", () => {
  const large: Answer = { l: Array.from({ length: 5000 }, (_, i) => ({ g: Array.from({ length: 10 }, (_, j) => [`name${j}`, `Value ${i} of ${j}`] as [string, Answer]) })), ids: [] };
  test("are shown and searched quickly", () => {
    const begin = performance.now();
    expect(rows(large, openAtFirst(large), new Map())).toHaveLength(62);
    // Far more than it takes, because other tests run at the same time. What a user sees is in e2e/tests/api.spec.ts.
    expect(performance.now() - begin).toBeLessThan(1000);
    const middle = performance.now();
    expect(search(large, "value 4999 of 9").places).toEqual([[4999, "name9"]]);
    expect(search(large, "value").places).toHaveLength(200);
    expect(performance.now() - middle).toBeLessThan(3000);
  });
});
