import type { PageElement } from "@/lib/types";

/** Picking on a page. An element is its place in the list, in which an element comes before what's inside it. */

const LONGEST_NAME = 40;
const MOST_FOUND = 20;

const size = ({ box }: PageElement) => box[2] * box[3];
const looksLike = (a: PageElement, b: PageElement) => a.text === b.text && a.box.every((n, i) => n === b.box[i]);

export function smallestAt(elements: PageElement[], x: number, y: number): number | null {
  let best: number | null = null;
  // What lies in front hides the rest, however small that is.
  const isBetter = (a: PageElement, b: PageElement) => (a.front === b.front ? size(a) <= size(b) : a.front);
  elements.forEach(({ box: [left, top, width, height] }, i) => {
    const inside = x >= left && x < left + width && y >= top && y < top + height;
    if (inside && (best === null || isBetter(elements[i], elements[best]))) best = i;
  });
  return best;
}

/** The elements around this one, from the inside out. */
function around(elements: PageElement[], index: number): number[] {
  const result = [];
  for (let i = elements[index].parent; i !== null; i = elements[i].parent) result.push(i);
  return result;
}

export function larger(elements: PageElement[], picked: number): number | null {
  // An element that looks the same would seem as if nothing happened.
  return around(elements, picked).find((i) => !looksLike(elements[i], elements[picked])) ?? null;
}

/** One step back towards what was tapped. */
export function smaller(elements: PageElement[], picked: number, tapped: number): number | null {
  const inside = [tapped, ...around(elements, tapped)];
  const steps = inside.slice(0, inside.indexOf(picked)).filter((i) => !looksLike(elements[i], elements[picked]));
  const next = steps.at(-1);
  if (next === undefined) return null;
  return inside.find((i) => looksLike(elements[i], elements[next])) ?? next;
}

/** The label or heading in front of an element. A picture says best itself what it is. */
export function suggestName(elements: PageElement[], index: number): string | null {
  const { text, parent, kind, label } = elements[index];
  const described = kind === "picture" ? asName(label) : null;
  if (described) return described;
  if (parent !== null) {
    const whole = elements[parent].text;
    const inFront = asName(whole.slice(0, Math.max(0, whole.indexOf(text))));
    if (inFront && text && whole !== text) return inFront;
  }
  for (const i of [index, ...around(elements, index).slice(0, 2)]) {
    for (let before = i - 1; before >= 0; before--) {
      if (elements[before].parent !== elements[i].parent) continue;
      const name = asName(elements[before].text);
      if (name) return name;
      break;
    }
  }
  return null;
}

function asName(text: string): string | null {
  const name = text.split("\n").at(-1)!.trim().replace(/[\s:：]+$/, "");
  return name && name.length <= LONGEST_NAME ? name : null;
}

/** Without case, accents and Arabic vowel signs. */
export const plain = (text: string) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/g, " ").trim();

const MOST_LIKELY = 30;
const SMALLEST_LIKELY = 80; // pixels each way, for pictures

/** What people often want to watch: numbers, pictures, headings and lists. Not what's in menus. */
export function likely(elements: PageElement[]): number[] {
  const result: number[] = [];
  const isMinor = (i: number) => ["nav", "footer"].includes(elements[i].tag);
  for (const [i, { kind, number, tag, box }] of elements.entries()) {
    const isPicture = kind === "picture" && box[2] >= SMALLEST_LIKELY && box[3] >= SMALLEST_LIKELY;
    if (!isPicture && !number && kind !== "list" && !/^h[1-3]$/.test(tag)) continue;
    if (kind !== "list" && number && elements.some((e, j) => e.number?.value === number.value && !looksLike(e, elements[i]) && around(elements, j).includes(i))) continue;
    const outer = around(elements, i);
    // The outermost of those that look the same. And nothing that's inside of another one of its kind.
    if (outer.some((o) => isMinor(o) || (result.includes(o) && looksLike(elements[o], elements[i]))) || isMinor(i)) continue;
    result.push(i);
    if (result.length === MOST_LIKELY) break;
  }
  return result;
}

/** The smallest elements that contain the text, or are described by it. */
export function findText(elements: PageElement[], wanted: string): number[] {
  const search = plain(wanted);
  if (!search) return [];
  const matches = new Set(elements.flatMap((element, i) => (plain(`${element.text}\n${element.label}`).includes(search) ? [i] : [])));
  const outer = new Set([...matches].flatMap((i) => around(elements, i)));
  return [...matches].filter((i) => !outer.has(i)).slice(0, MOST_FOUND);
}
