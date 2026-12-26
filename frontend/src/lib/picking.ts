import type { PageElement } from "@/lib/types";

/** Picking on a page. An element is its place in the list, in which an element comes before what's inside it. */

const LONGEST_NAME = 40;
const MOST_FOUND = 20;

const size = ({ box }: PageElement) => box[2] * box[3];
const looksLike = (a: PageElement, b: PageElement) => a.text === b.text && a.box.every((n, i) => n === b.box[i]);

export function smallestAt(elements: PageElement[], x: number, y: number): number | null {
  let best: number | null = null;
  elements.forEach(({ box: [left, top, width, height] }, i) => {
    const inside = x >= left && x < left + width && y >= top && y < top + height;
    if (inside && (best === null || size(elements[i]) <= size(elements[best]))) best = i;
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

/** The label or heading in front of an element. */
export function suggestName(elements: PageElement[], index: number): string | null {
  const { text, parent } = elements[index];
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
const plain = (text: string) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/g, " ").trim();

/** The smallest elements that contain the text. */
export function findText(elements: PageElement[], wanted: string): number[] {
  const search = plain(wanted);
  if (!search) return [];
  const matches = new Set(elements.flatMap((element, i) => (plain(element.text).includes(search) ? [i] : [])));
  const outer = new Set([...matches].flatMap((i) => around(elements, i)));
  return [...matches].filter((i) => !outer.has(i)).slice(0, MOST_FOUND);
}
