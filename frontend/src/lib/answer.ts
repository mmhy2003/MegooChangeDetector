import { plain } from "@/lib/picking";
import { wordsFor } from "@/lib/rules";
import type { Answer, PathPart, Place, Rule } from "@/lib/types";

/** The answer of an API, as the screen shows it. How it's made is in backend/app/fetching/answer.py. */

const AT_ONCE = 50; // entries of a list, and as many more each time
const MOST_FOUND = 200;
const LONGEST_NAME = 100;
const LONG = 40; // characters. Then there may be no room for all of it in one line

type List = Extract<Answer, { l: Answer[] }>;
type Group = Extract<Answer, { g: unknown }>;

export const isList = (value: Answer): value is List => typeof value === "object" && value !== null && "l" in value;
export const isGroup = (value: Answer): value is Group => typeof value === "object" && value !== null && "g" in value;

/** What a single value says. Lists and groups say nothing by themselves. */
export function wordsIn(value: Answer): string {
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return String(value);
  if (value === null || isList(value) || isGroup(value)) return "";
  return "n" in value ? value.n : value.t;
}

const amount = (n: number, unit: string) => `${n} ${unit}${n === 1 ? "" : "s"}`;

export function shortly(value: Answer): string {
  if (isList(value)) return value.l.length ? `list of ${value.l.length}` : "Empty list";
  if (isGroup(value)) return value.g.length ? amount(value.g.length, "value") : "Empty";
  return wordsIn(value) || "Empty now";
}

const inside = (value: Answer): [string | number, Answer][] => (isList(value) ? value.l.map((entry, i) => [i, entry]) : isGroup(value) ? value.g : []);

export const keyOf = (place: Place) => JSON.stringify(place);
export const labelOf = (place: Place) => {
  const last = place.at(-1);
  return last === undefined ? "Everything" : typeof last === "number" ? String(last + 1) : last;
};

export function at(answer: Answer, place: Place): Answer {
  return place.reduce<Answer>((value, step) => {
    const found = typeof step === "number" ? isList(value) && value.l[step] : isGroup(value) && value.g.find(([name]) => name === step)?.[1];
    return found === undefined ? null : found;
  }, answer);
}

// As rows

/** Whether it has to be opened to read all of it. */
export const isLong = (value: Answer) => wordsIn(value).length > LONG || wordsIn(value).includes("\n");

export type ValueRow = { key: string; place: Place; label: string; level: number; value: Answer; canOpen: boolean; isOpen: boolean };
/** Stands for the entries of `key` that aren't shown yet. */
export type MoreRow = { key: string; more: number; level: number };

export const ROOT = keyOf([]);

/** The first level, and the first entry of each list in it. */
export function openAtFirst(answer: Answer): Set<string> {
  const lists = isList(answer) ? [[]] : isGroup(answer) ? answer.g.filter(([, value]) => isList(value) && value.l.length).map(([name]) => [name]) : [];
  return new Set([ROOT, ...lists.flatMap((place) => [keyOf(place), keyOf([...place, 0])])]);
}

/** `shown` is how many of each are shown, if that's more than at first. */
export function rows(answer: Answer, opened: ReadonlySet<string>, shown: ReadonlyMap<string, number>): (ValueRow | MoreRow)[] {
  const result: (ValueRow | MoreRow)[] = [];
  const add = (value: Answer, place: Place) => {
    const key = keyOf(place);
    const level = place.length;
    const children = inside(value);
    const canOpen = children.length > 0 || isLong(value);
    const isOpen = canOpen && opened.has(key);
    result.push({ key, place, label: labelOf(place), level, value, canOpen, isOpen });
    if (!isOpen) return;
    const most = shown.get(key) ?? AT_ONCE;
    for (const [step, child] of children.slice(0, most)) add(child, [...place, step]);
    if (children.length > most) result.push({ key, more: children.length - most, level: level + 1 });
  };
  add(answer, []);
  return result;
}

export const showMore = (shown: ReadonlyMap<string, number>, key: string) => new Map(shown).set(key, (shown.get(key) ?? AT_ONCE) + AT_ONCE);

/** Where a text is, in a name or a value. */
export function search(answer: Answer, text: string): { places: Place[]; isCut: boolean } {
  const wanted = plain(text);
  const places: Place[] = [];
  if (!wanted) return { places, isCut: false };
  const isPlain = /^[\x20-\x7e]*$/;
  // Most texts have no accents, and leaving these out takes long for a hundred thousand of them.
  const fits = (words: string) => (isPlain.test(words) ? words.toLowerCase() : plain(words)).includes(wanted);
  const look = (value: Answer, place: Place): boolean => {
    const last = place.at(-1);
    if (place.length && ((typeof last === "string" && fits(last)) || fits(wordsIn(value)))) places.push(place);
    return places.length > MOST_FOUND || inside(value).some(([step, child]) => look(child, [...place, step]));
  };
  const isCut = look(answer, []);
  return { places: places.slice(0, MOST_FOUND), isCut };
}

// The way to a value, as it's saved

const by = (list: List, index: number, name: string): PathPart => ({ by: name, is: wordsIn(at(list.l[index], [name])) });

/** With the best id of each list on the way. */
export function pathTo(answer: Answer, place: Place): PathPart[] {
  return place.map((step, i) => {
    if (typeof step === "string") return { name: step };
    const list = at(answer, place.slice(0, i)) as List;
    return list.ids.length ? by(list, step, list.ids[0]) : { at: step };
  });
}

const isSame = (a: PathPart, b: PathPart) => JSON.stringify(a) === JSON.stringify(b);

/** For each list on the way: how its entry can be found. `step` is the part of the path that says so. */
export function waysTo(answer: Answer, place: Place, path: PathPart[]): { step: number; list: string; ways: PathPart[] }[] {
  return place.flatMap((index, step) => {
    if (typeof index === "string") return [];
    const list = at(answer, place.slice(0, step)) as List;
    const ways: PathPart[] = [...list.ids.map((name) => by(list, index, name)), { at: index }];
    const other = ways.some((way) => isSame(way, path[step])) ? [] : [path[step]];
    const before = place[step - 1];
    return [{ step, list: typeof before === "string" ? before : "the list", ways: [...other, ...ways] }];
  });
}

export function sentenceFor(part: PathPart): string {
  if ("by" in part) return `The one with ${part.by} ${part.is}, wherever it is`;
  if ("at" in part) return part.at === 0 ? "Always the first one" : `Always number ${part.at + 1}`;
  return part.name;
}

/** Where the path leads in this answer. null: nowhere, or it isn't certain. */
export function placeOf(answer: Answer, path: PathPart[]): Place | null {
  let value = answer;
  const place: Place = [];
  for (const part of path) {
    let step: string | number = -1;
    if ("name" in part) {
      if (isGroup(value) && value.g.some(([name]) => name === part.name)) step = part.name;
    } else if (isList(value)) {
      if ("at" in part) step = part.at < value.l.length ? part.at : -1;
      else {
        const fitting = value.l.flatMap((entry, i) => (isGroup(entry) && wordsIn(at(entry, [part.by])) === part.is ? [i] : []));
        if (fitting.length === 1) step = fitting[0];
      }
    }
    if (step === -1) return null;
    value = at(value, [step]);
    place.push(step);
  }
  return place;
}

/** "orders 4821, state" */
export function nameFor(path: PathPart[]): string {
  if (!path.length) return "Everything";
  const entry = path.findLastIndex((part) => !("name" in part));
  const words = (part: PathPart) => ("name" in part ? part.name : "by" in part ? part.is : String(part.at + 1));
  const last = path.at(-1)!;
  if (entry === -1) return words(last).slice(0, LONGEST_NAME);
  const list = path[entry - 1];
  const which = `${list && "name" in list ? list.name : "Entry"} ${words(path[entry])}`;
  return (entry === path.length - 1 ? which : `${which}, ${words(last)}`).slice(0, LONGEST_NAME);
}

// When to tell about it

export type ValueKind = "text" | "number" | "text_with_number" | "yes_no" | "list" | "group" | "empty";

export function kindOf(value: Answer): ValueKind {
  if (isList(value)) return "list";
  if (isGroup(value)) return "group";
  if (typeof value === "boolean") return "yes_no";
  if (value === null || value === "") return "empty";
  if (typeof value === "string") return "text";
  return "n" in value ? "number" : "text_with_number";
}

const rule = (code: Rule["rule"], wanted: string | null = null): Rule => ({ rule: code, wanted, point: null });
const [CHANGES, CONTAINS, LACKS, GONE] = [rule("changes"), rule("contains"), rule("lacks"), rule("gone")];
const NUMBERS = [rule("below"), rule("above")];
const BOTH = [CHANGES, ...NUMBERS, CONTAINS, LACKS, GONE];

const RULES: Record<ValueKind, Rule[]> = {
  text: [CHANGES, CONTAINS, LACKS, GONE],
  number: [CHANGES, ...NUMBERS, GONE],
  text_with_number: BOTH,
  yes_no: [CHANGES, rule("becomes", "true"), rule("becomes", "false"), GONE],
  list: [rule("added"), rule("word"), CHANGES, GONE],
  group: [CHANGES, CONTAINS, LACKS, GONE],
  empty: BOTH, // nobody knows what it will be
};

export const rulesFor = (kind: ValueKind) => RULES[kind];

/** After "Tell me when". */
export function wordsOf({ rule, wanted }: Rule, kind: ValueKind): string {
  if (rule === "becomes") return `it becomes ${wanted}`;
  if (rule !== "changes") return wordsFor(rule, null);
  return kind === "text" ? "the text changes" : kind === "number" ? "the number changes" : kind === "list" || kind === "group" ? "anything in it changes" : "it changes";
}
