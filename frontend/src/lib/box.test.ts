import { expect, test } from "vitest";

import { drawn, fits, moved, overlaps, sized, startingBox, type Corner } from "@/lib/box";
import type { Box } from "@/lib/types";

const PAGE = { width: 1280, height: 9000 };
const BOX: Box = [100, 200, 300, 400];

test("it stays on the page when it's moved", () => {
  expect(moved(BOX, 10, -20, PAGE)).toEqual([110, 180, 300, 400]);
  expect(moved(BOX, -500, -500, PAGE)).toEqual([0, 0, 300, 400]);
  expect(moved(BOX, 5000, 50_000, PAGE)).toEqual([980, 8600, 300, 400]);
  expect(moved(BOX, 0.4, 0.6, PAGE)).toEqual([100, 201, 300, 400]); // whole pixels
});

test.each<[Corner, Box]>([
  ["nw", [110, 220, 290, 380]],
  ["ne", [100, 220, 310, 380]],
  ["sw", [110, 200, 290, 420]],
  ["se", [100, 200, 310, 420]],
])("the corner %s", (corner, expected) => {
  expect(sized(BOX, corner, 10, 20, PAGE)).toEqual(expected);
});

test("a corner can go past the opposite one, and never too close to it", () => {
  expect(sized(BOX, "se", -400, 0, PAGE)).toEqual([0, 200, 100, 400]);
  expect(sized(BOX, "nw", 295, 0, PAGE)).toEqual([384, 200, 16, 400]);
  expect(sized([0, 0, 20, 20], "se", -19, -19, PAGE)).toEqual([0, 0, 16, 16]);
  expect(sized([1260, 8980, 20, 20], "nw", 100, 100, PAGE)).toEqual([1264, 8984, 16, 16]);
});

test("it's never too tall to compare, and stays on the page", () => {
  expect(sized(BOX, "se", 5000, 5000, PAGE)).toEqual([100, 200, 1180, 4000]);
  expect(sized([0, 5000, 100, 100], "nw", 0, -5000, PAGE)).toEqual([0, 1100, 100, 4000]);
  expect(sized([0, 8000, 100, 100], "se", 0, 5000, PAGE)).toEqual([0, 8000, 100, 1000]);
});

test("drawn from anywhere to anywhere", () => {
  expect(drawn([500, 600], [100, 100], PAGE)).toEqual([100, 100, 400, 500]);
  expect(drawn([500, 600], [502, 601], PAGE)).toEqual([500, 600, 16, 16]);
  expect(drawn([1275, 10], [2000, -5], PAGE)).toEqual([1264, 0, 16, 16]);
});

test("where it starts: in the middle of what can be seen, half as wide and tall", () => {
  expect(startingBox([0, 0, 1280, 800], PAGE)).toEqual([320, 200, 640, 400]);
  expect(startingBox([200, 3000, 400, 200], PAGE)).toEqual([300, 3050, 200, 100]);
  expect(startingBox([0, 0, 1280, 9000], PAGE)).toEqual([320, 2500, 640, 4000]);
  expect(startingBox([0, 0, 20, 20], { width: 1280, height: 20 })).toEqual([2, 2, 16, 16]);
});

test("whether it fits, and what lies on it", () => {
  expect([fits(BOX, PAGE), fits([0, 0, 1281, 20], PAGE), fits([0, 8990, 20, 20], PAGE), fits([0, 0, 15, 20], PAGE)]).toEqual([true, false, false, false]);
  expect([fits([0, 0, 20, 4001], PAGE), fits([0.5, 0, 20, 20], PAGE), fits([0, -1, 20, 20], PAGE)]).toEqual([false, false, false]);
  expect(overlaps(BOX, [390, 590, 100, 100])).toBe(true);
  expect(overlaps(BOX, [400, 600, 100, 100])).toBe(false);
});
