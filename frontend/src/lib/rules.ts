import { plain } from "@/lib/picking";
import type { Level, PageElement, Point, Rule, RuleCode } from "@/lib/types";

/** When to tell about a part of a page. What each rule does is in backend/app/checks/rules.py. */

export type Kind = "text" | "number" | "list" | "picture" | "empty" | "frame" | "page" | "box";

export const KINDS: Record<Kind, string> = {
  text: "Text",
  number: "Number",
  list: "List",
  picture: "Picture",
  empty: "Empty place",
  frame: "Embedded page",
  page: "Whole page",
  box: "Box on the page",
};

const LIST: RuleCode[] = ["added", "changes", "word", "picture"];
const CHOICES: Record<Kind, RuleCode[]> = {
  text: ["changes", "contains", "lacks", "gone"],
  number: ["changes", "below", "above", "gone"],
  list: LIST,
  page: LIST,
  picture: ["replaced", "looks", "gone"],
  empty: ["appears"],
  frame: ["gone", "looks"], // what's inside isn't ours to read
  box: ["looks"],
};
const ALL: RuleCode[] = ["changes", "contains", "lacks", "below", "above", "gone", "added", "word", "picture", "appears", "replaced", "looks"];

const WORDS: Record<RuleCode, string> = {
  changes: "the text changes",
  contains: "it contains",
  lacks: "it no longer contains",
  below: "it falls below",
  above: "it rises above",
  gone: "it disappears or comes back",
  added: "something new is added",
  word: "a word appears in it",
  picture: "a picture appears in it",
  appears: "something appears in it",
  replaced: "it's a different picture",
  looks: "it looks different",
  becomes: "it becomes",
  other_file: "it's another file",
};

export const LEVELS: Record<Level, string> = { little: "A little", clearly: "Clearly", very: "Very" };
const USUAL_LEVEL: Level = "clearly";

export const EVERY_CHANGE: Rule = { rule: "changes", wanted: null, point: null };

/** What the rule needs from the user. */
export const needs = (code: RuleCode): "word" | "number" | "level" | null =>
  code === "looks" ? "level" : code === "below" || code === "above" ? "number" : code === "contains" || code === "lacks" || code === "word" ? "word" : null;

/** null is the whole page. */
export function kindOf(element: PageElement | null): Kind {
  if (!element) return "page";
  return element.kind === "text" && element.number ? "number" : element.kind;
}

/** Without a kind, such as for a typed selector, everything is possible. The first is the usual one. */
export function choicesFor(kind: Kind | null, text = ""): RuleCode[] {
  if (kind === null) return ALL;
  // "3 left in stock" and "14 January" are words as well.
  if (kind === "number" && /\p{L}{3}/u.test(text)) return ["changes", "below", "above", "contains", "lacks", "gone"];
  return CHOICES[kind];
}

export function wordsFor(code: RuleCode, kind: Kind | null): string {
  if (code !== "changes" || kind === null || kind === "text") return WORDS[code];
  return kind === "number" ? "the number changes" : "anything in it changes";
}

/** After "Tells you when". "value": of an API. */
export function sentence({ rule, wanted }: Rule, kind: Kind | "value" | null = null): string {
  if (rule === "becomes") return `it becomes ${wanted}`;
  if (kind === "value") return rule === "changes" ? "it changes" : sentence({ rule, wanted, point: null });
  if (rule === "word") return `“${wanted}” appears in it`;
  if (rule === "looks") return `it looks ${wanted === "little" ? "a little" : (wanted ?? USUAL_LEVEL)} different`;
  const words = wordsFor(rule, kind);
  return needs(rule) === "word" ? `${words} “${wanted}”` : needs(rule) === "number" ? `${words} ${wanted}` : words;
}

/** Another choice for the same part. A number is no word, so what was typed only stays if it fits. */
export function withRule(rule: Rule, code: RuleCode): Rule {
  const stays = needs(code) === needs(rule.rule);
  return { ...rule, rule: code, wanted: stays ? rule.wanted : needs(code) === "level" ? USUAL_LEVEL : null };
}

/** Whether it's about how a part looks, and not about its text. */
export const isPicture = ({ rule }: Rule) => rule === "replaced" || rule === "looks";

/** Whether a check has to load the page completely. As NEEDS_BROWSER in backend/app/checks/rules.py. */
export const needsBrowser = (rule: Rule) => isPicture(rule) || rule.rule === "gone" || rule.rule === "picture" || rule.rule === "appears";

export const isSame = (a: Rule, b: Rule) => a.rule === b.rule && (needs(a.rule) === null || a.wanted === b.wanted);

/** What's missing before it can be saved. */
export function missing({ rule, wanted }: Rule): string | null {
  const what = needs(rule);
  if (what === "word" && !plain(wanted ?? "")) return "Say which word.";
  if (what === "number" && !/^-?\d{1,15}(\.\d{1,6})?$/.test(wanted ?? "")) return "Say which number.";
  return null;
}

// Numbers

const other = (point: Point): Point => (point === "." ? "," : ".");

/** How the page writes decimals. For "1.299" that isn't clear, and thousands are more likely. */
export function pointOf({ number, text }: PageElement): Point | null {
  if (!number?.other) return number?.point ?? null;
  return other(signIn(text));
}

const signIn = (text: string) => (/\d,\d{3}/.test(text) ? "," : ".");

/** The number, and if it can be read in another way, that one with what it would mean for the page. */
export function readNumber({ number, text }: PageElement, point: Point | null): { value: string; other: { value: string; point: Point } | null } | null {
  if (!number) return null;
  if (!number.other) return { value: number.value, other: null };
  const sign = signIn(text);
  return point === sign
    ? { value: number.other, other: { value: number.value, point: other(sign) } }
    : { value: number.value, other: { value: number.other, point: sign } };
}

/** The way the user writes numbers. */
export function written(value: string): string {
  const decimals = value.split(".")[1]?.length ?? 0;
  return new Intl.NumberFormat(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(Number(value));
}

const WHOLE_TEXT = 200; // characters. A longer text was cut, so what isn't in it can still be there

/** Whether it's so at the moment. Then it only counts when it happens again. */
export function alreadyTrue(rule: Rule, element: PageElement | null): boolean {
  if (!element || missing(rule)) return false;
  const has = () => plain(element.text).includes(plain(rule.wanted!));
  if (rule.rule === "contains") return has();
  if (rule.rule === "lacks") return element.text.length < WHOLE_TEXT && !has();
  const now = readNumber(element, rule.point);
  if (!now) return false;
  if (rule.rule === "below") return Number(now.value) < Number(rule.wanted);
  return rule.rule === "above" && Number(now.value) > Number(rule.wanted);
}
