import type { Box } from "@/lib/types";

/** A box that is drawn on a page, in whole pixels of the page. */

export type Point = [number, number];
export type Page = { width: number; height: number };
export type Corner = "nw" | "ne" | "sw" | "se";
export const CORNERS: Corner[] = ["nw", "ne", "sw", "se"];

export const TALLEST = 4000; // that can be compared. As in backend/app/pages/shots.py
const SMALLEST = 16; // as in backend/app/watches/schemas.py

const between = (least: number, value: number, most: number) => Math.min(most, Math.max(least, value));

export function moved([x, y, width, height]: Box, dx: number, dy: number, page: Page): Box {
  return [Math.round(between(0, x + dx, page.width - width)), Math.round(between(0, y + dy, page.height - height)), width, height];
}

/** From where it starts to where the finger is, in one direction. It never gets too small, and stays on the page. */
function along(from: number, to: number, end: number, longest: number): [number, number] {
  const [start, goal] = [Math.round(between(0, from, end)), Math.round(between(0, to, end))];
  const length = between(SMALLEST, Math.abs(goal - start), longest);
  const first = goal < start ? start - length : start;
  return [between(0, first, end - length), length];
}

export function drawn(from: Point, to: Point, page: Page): Box {
  const [x, width] = along(from[0], to[0], page.width, page.width);
  const [y, height] = along(from[1], to[1], page.height, Math.min(TALLEST, page.height));
  return [x, y, width, height];
}

/** The opposite corner stays where it is. This one can go past it. */
export function sized([x, y, width, height]: Box, corner: Corner, dx: number, dy: number, page: Page): Box {
  const [isTop, isLeft] = [corner.startsWith("n"), corner.endsWith("w")];
  const opposite: Point = [isLeft ? x + width : x, isTop ? y + height : y];
  const ours: Point = [(isLeft ? x : x + width) + dx, (isTop ? y : y + height) + dy];
  // Something that would be smaller than possible grows in the direction it's in.
  if (Math.abs(ours[0] - opposite[0]) < SMALLEST) ours[0] = opposite[0] + (isLeft ? -SMALLEST : SMALLEST);
  if (Math.abs(ours[1] - opposite[1]) < SMALLEST) ours[1] = opposite[1] + (isTop ? -SMALLEST : SMALLEST);
  return drawn(opposite, ours, page);
}

/** In the middle of what can be seen of the page. */
export function startingBox([x, y, width, height]: Box, page: Page): Box {
  const [wide, tall] = [between(SMALLEST, width / 2, page.width), between(SMALLEST, height / 2, Math.min(TALLEST, page.height))].map(Math.round);
  return moved([0, 0, wide, tall], x + (width - wide) / 2, y + (height - tall) / 2, page);
}

export const fits = (box: Box, page: Page) => {
  const [x, y, width, height] = box;
  return box.every(Number.isInteger) && x >= 0 && y >= 0 && width >= SMALLEST && height >= SMALLEST && x + width <= page.width && y + height <= page.height && height <= TALLEST;
};

export const overlaps = ([x, y, width, height]: Box, [left, top, wide, tall]: Box) => x < left + wide && left < x + width && y < top + tall && top < y + height;
