import { expect, test } from "vitest";

import { alreadyTrue, choicesFor, isSame, kindOf, missing, needsBrowser, pointOf, readNumber, sentence, withRule, wordsFor, written } from "@/lib/rules";
import type { PageElement, Rule, RuleCode } from "@/lib/types";

const element = (text: string, more: Partial<PageElement> = {}): PageElement => ({
  selector: "#x",
  tag: "p",
  text,
  box: [0, 0, 10, 10],
  parent: null,
  kind: "text",
  label: "",
  front: false,
  number: null,
  ...more,
});
const rule = (code: RuleCode, wanted: string | null = null, point: Rule["point"] = null): Rule => ({ rule: code, wanted, point });

const PRICE = element("€49.00", { number: { value: "49.00", other: null, point: "." } });
const UNCLEAR = element("€1.299", { number: { value: "1299", other: "1.299", point: null } });

test("each kind of part offers its choices, in order", () => {
  const offered = (part: PageElement | null) => choicesFor(kindOf(part), part?.text).map((code) => wordsFor(code, kindOf(part)));
  expect(offered(element("Confirmed"))).toEqual(["the text changes", "it contains", "it no longer contains", "it disappears or comes back"]);
  expect(offered(PRICE)).toEqual(["the number changes", "it falls below", "it rises above", "it disappears or comes back"]);
  const list = ["something new is added", "anything in it changes", "a word appears in it", "a picture appears in it"];
  expect(offered(element("a b", { kind: "list" }))).toEqual(list);
  expect(offered(null)).toEqual(list);
  expect(offered(element("", { kind: "picture" }))).toEqual(["it's a different picture", "it looks different", "it disappears or comes back"]);
  expect(offered(element("", { kind: "empty" }))).toEqual(["something appears in it"]);
  expect(offered(element("", { kind: "frame" }))).toEqual(["it disappears or comes back", "it looks different"]);
  expect(choicesFor("box")).toEqual(["looks"]);
  expect(choicesFor(null)).toHaveLength(12);
});

test("a number among words can also be watched for words", () => {
  const stock = element("3 left in stock", { number: { value: "3", other: null, point: null } });
  expect(choicesFor(kindOf(stock), stock.text)).toEqual(["changes", "below", "above", "contains", "lacks", "gone"]);
});

test("sentences", () => {
  const codes: RuleCode[] = ["contains", "lacks", "word"];
  expect(codes.map((code) => sentence(rule(code, "Sale")))).toEqual(["it contains “Sale”", "it no longer contains “Sale”", "“Sale” appears in it"]);
  expect(sentence(rule("below", "45.5"))).toBe("it falls below 45.5");
  expect(sentence(rule("gone"))).toBe("it disappears or comes back");
  expect(sentence(rule("changes"), "page")).toBe("anything in it changes");
  expect(sentence(rule("replaced"))).toBe("it's a different picture");
  expect(["little", "clearly", "very"].map((level) => sentence(rule("looks", level)))).toEqual(["it looks a little different", "it looks clearly different", "it looks very different"]);
});

test.each([
  [rule("contains", "sale"), element("Big SÁLE"), true],
  [rule("contains", "sale"), element("Shoes"), false],
  [rule("contains", ""), element("Shoes"), false],
  [rule("lacks", "sale"), element("Shoes"), true],
  [rule("lacks", "sale"), element("x".repeat(200)), false], // there could be more
  [rule("below", "50"), PRICE, true],
  [rule("below", "49"), PRICE, false],
  [rule("above", "48.99"), PRICE, true],
  [rule("above", "1000"), UNCLEAR, true],
  [rule("above", "1000", "."), UNCLEAR, false],
  [rule("changes"), PRICE, false],
  [rule("added"), null, false],
])("whether %j is so already", (wanted, part, expected) => {
  expect(alreadyTrue(wanted, part)).toBe(expected);
});

test("a number that can be read in two ways", () => {
  expect(pointOf(UNCLEAR)).toBe(",");
  expect(readNumber(UNCLEAR, ",")).toEqual({ value: "1299", other: { value: "1.299", point: "." } });
  expect(readNumber(UNCLEAR, ".")).toEqual({ value: "1.299", other: { value: "1299", point: "," } });
  expect(pointOf(PRICE)).toBe(".");
  expect(readNumber(PRICE, ".")).toEqual({ value: "49.00", other: null });
  expect(written("1299.50")).toBe("1,299.50");
});

test("what's missing, and what's the same", () => {
  expect([missing(rule("word", " ")), missing(rule("below", "")), missing(rule("below", "1e5"))]).toEqual(["Say which word.", "Say which number.", "Say which number."]);
  expect([missing(rule("below", "-4.5")), missing(rule("gone"))]).toEqual([null, null]);
  expect(isSame(rule("gone", "x"), rule("gone"))).toBe(true);
  expect(isSame(rule("below", "45"), rule("below", "44"))).toBe(false);
});

test("what was typed stays if it fits the new choice", () => {
  expect(withRule(rule("below", "45", "."), "above")).toEqual(rule("above", "45", "."));
  expect(withRule(rule("below", "45", "."), "contains")).toEqual(rule("contains", null, "."));
  expect(withRule(rule("contains", "very"), "looks")).toEqual(rule("looks", "clearly"));
  expect(withRule(rule("looks", "very"), "replaced")).toEqual(rule("replaced"));
  expect([needsBrowser(rule("gone")), needsBrowser(rule("looks")), needsBrowser(rule("replaced")), needsBrowser(rule("below", "4"))]).toEqual([true, true, true, false]);
});

test("the sentence for a value of an API", () => {
  expect(sentence(rule("becomes", "true"), "value")).toBe("it becomes true");
  expect(sentence(rule("changes"), "value")).toBe("it changes");
  expect(sentence(rule("below", "5"), "value")).toBe("it falls below 5");
});
