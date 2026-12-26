// Reads the real stylesheet, so a colour changed later is checked too.
import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

const css = readFileSync("src/app/globals.css", "utf8");

function colours(selector: string): Record<string, string> {
  const block = css.match(new RegExp(`^${selector.replace(".", "\\.")} \\{([^}]*)\\}`, "m"));
  if (!block) throw new Error(`no ${selector} in globals.css`);
  return Object.fromEntries([...block[1].matchAll(/--([\w-]+):\s*(#[0-9A-Fa-f]{6});/g)].map((m) => [m[1], m[2]]));
}

function brightness(hex: string) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string) {
  const [light, dark] = [brightness(a), brightness(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

const modes = { light: colours(":root"), dark: colours(".dark") };

const TEXT: [text: string, on: string][] = [
  ["foreground", "background"],
  ["foreground", "card"],
  ["foreground", "accent"],
  ["muted-foreground", "background"],
  ["muted-foreground", "card"],
  ["muted-foreground", "muted"],
  ["primary-foreground", "primary"],
  ["highlight-foreground", "highlight"],
  ["attention-foreground", "attention"],
  ["attention-surface-foreground", "attention-surface"],
  ["attention", "background"],
  ["attention", "card"],
];

for (const [mode, colour] of Object.entries(modes)) {
  test.each(TEXT)(`${mode}: %s is readable on %s`, (text, on) => {
    expect(contrast(colour[text], colour[on])).toBeGreaterThanOrEqual(4.5);
  });
  test.each(["background", "card"])(`${mode}: input borders are visible on %s`, (on) => {
    expect(contrast(colour.input, colour[on])).toBeGreaterThanOrEqual(3);
  });
  test(`${mode}: the keyboard focus ring is visible`, () => {
    expect(contrast(colour.ring, colour.background)).toBeGreaterThanOrEqual(3);
  });
}

test("the agreed colours are used", () => {
  expect(modes.light).toMatchObject({ background: "#F4F7F7", primary: "#0B4550", highlight: "#FFD166", attention: "#B53A1E" });
  expect(modes.dark).toMatchObject({ background: "#0C1C20", primary: "#FFB71B", highlight: "#FFB71B", attention: "#FF8F75" });
});
