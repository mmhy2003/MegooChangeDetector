import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

import { checkScreen, restyle, watchForErrors } from "./screens.ts";
import { ALL_SIZES, SHOWN, SIGNED_IN, type Shown } from "../sizes.ts";

/** Every page.tsx of the frontend. scripts/test.sh compares this list with the files. */
const SCREENS: Record<string, (shown: Shown) => string[]> = {
  "(account)/setup/page.tsx": () => [], // only without an account, see setup-screen.spec.ts
  "(account)/sign-in/page.tsx": () => ["/sign-in"],
  "(app)/(changes)/page.tsx": () => ["/"],
  "(app)/(changes)/changes/[id]/page.tsx": ({ change }) => [`/changes/${change}`],
  "(app)/(changes)/changes/ignored/page.tsx": () => ["/changes/ignored"],
  "(app)/[...missing]/page.tsx": () => ["/nothing/here"],
  "(app)/logins/[id]/page.tsx": ({ login }) => [`/logins/${login}`],
  "(app)/logins/new/page.tsx": () => ["/logins/new"],
  "(app)/logins/page.tsx": () => ["/logins"],
  "(app)/settings/page.tsx": () => ["/settings"],
  "(app)/watches/[id]/edit/page.tsx": ({ arabic }) => [`/watches/${arabic}/edit`],
  "(app)/watches/[id]/page.tsx": ({ long, arabic }) => [`/watches/${long}`, `/watches/${arabic}`],
  "(app)/watches/new/page.tsx": () => ["/watches/new"],
  "(app)/watches/page.tsx": () => ["/watches"],
  "(login-browser)/logins/[id]/sign-in/page.tsx": ({ login }) => [`/logins/${login}/sign-in`],
};

const shown = (): Shown => JSON.parse(readFileSync(SHOWN, "utf8"));
test.use({ storageState: SIGNED_IN });

for (const [file, paths] of Object.entries(SCREENS)) {
  if (paths({} as Shown).length === 0) continue;
  for (const colorScheme of ["light", "dark"] as const) {
    test(`${file}, ${colorScheme}`, async ({ page, context }) => {
      test.setTimeout(240_000);
      if (file.startsWith("(account)")) await context.clearCookies();
      // Only one login browser can be open, and there's one test for it in each colour.
      test.skip(file.startsWith("(login-browser)") && colorScheme === "dark");
      await page.emulateMedia({ colorScheme });
      const errors = watchForErrors(page);
      for (const path of paths(shown())) {
        await page.goto(path);
        for (const [size, viewport] of Object.entries(ALL_SIZES)) {
          await test.step(`${path} at ${size}`, async () => {
            await page.setViewportSize(viewport);
            await checkScreen(page, { largeText: viewport.width <= 390, strict: true });
          });
        }
      }
      // The browser itself notes an address that doesn't exist.
      expect(errors.filter((error) => !error.includes("404"))).toEqual([]);
    });
  }
}

test("titles say what's open", async ({ page }) => {
  const { long, arabic, change, login } = shown();
  const titles: [string, RegExp][] = [
    ["/", /^Changes · Megoo$/],
    [`/watches/${long}`, /^Donaudampf.* · Megoo$/],
    [`/watches/${arabic}/edit`, /^Edit موعد.* · Megoo$/],
    [`/changes/${change}`, /فبراير.* · Megoo$/],
    [`/logins/${login}`, /^Donaudampf.* · Megoo$/],
    ["/nothing/here", /^This page doesn't exist · Megoo$/],
  ];
  for (const [path, title] of titles) {
    await page.goto(path);
    await expect(page).toHaveTitle(title);
  }
});

test("an address that doesn't exist, signed in and signed out", async ({ page, context }) => {
  const answer = await page.goto("/nothing/here");
  expect(answer!.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "This page doesn't exist" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
  await page.getByRole("link", { name: "Go to Changes" }).click();
  await expect(page).toHaveURL("/");
  await context.clearCookies();
  await page.goto("/nothing/here");
  await expect(page).toHaveURL(/\/sign-in\?next=/);
});

test("in forced colours, what changed can be told apart", async ({ page }) => {
  await page.emulateMedia({ forcedColors: "active" });
  await page.goto(`/changes/${shown().change}`);
  const [mark, plain] = [page.locator("ins").first(), page.locator("dd").first()];
  const looks = (locator: typeof mark) => locator.evaluate((e) => { const s = getComputedStyle(e); return [s.backgroundColor, s.textDecorationLine, s.borderStyle, s.outlineStyle].join(); });
  expect(await looks(mark)).not.toBe(await looks(plain));
  await page.goto("/settings");
  const choice = page.getByRole("radio", { name: "Device" });
  await choice.focus();
  const outline = await choice.evaluate((e) => [e, e.closest("label")!].some((x) => getComputedStyle(x).outlineStyle !== "none"));
  expect(outline).toBe(true);
  const [on, off] = [page.locator("label:has(input:checked)").first(), page.locator("label:has(input[type=radio]:not(:checked))").first()];
  expect(await looks(on)).not.toBe(await looks(off));
});

test("with reduced motion, nothing moves", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const path of ["/", "/watches/new", `/logins/${shown().login}/sign-in`]) {
    await page.goto(path);
    await page.waitForTimeout(500);
    const moving = await page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running" && Number(a.effect!.getComputedTiming().duration) > 1).length);
    expect(moving, path).toBe(0);
  }
});

test("focus is somewhere sensible after deleting", async ({ page }) => {
  const add = async (name: string) =>
    (await (await page.request.post("/api/watches", { data: { url: "http://testsite:8000/", name, areas: [{ name: "A", selector: "h1" }] } })).json()).id;
  await page.goto(`/watches/${await add("Goes away")}`);
  await page.getByRole("button", { name: "Delete" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Delete" })).toBeFocused();
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL("/watches");
  await expect(page.getByRole("heading", { name: "Watches", level: 1 })).toBeFocused();
});

test("news is announced once", async ({ page }) => {
  await page.goto("/watches");
  await page.evaluate(() => {
    const heard: string[] = ((window as unknown as { heard: string[] }).heard = []);
    new MutationObserver((all) => {
      for (const { target } of all) {
        const live = (target instanceof Element ? target : target.parentElement)?.closest("[role=status],[role=alert],[aria-live]");
        if (live?.textContent) heard.push(live.textContent);
      }
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  await page.getByRole("button", { name: "Select" }).click();
  await page.getByRole("checkbox", { name: "Order 0" }).check();
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByText("Resumed 1 watch.")).toBeVisible();
  await page.waitForTimeout(6000); // the watch is checked meanwhile, and the list changes several times
  const heard = await page.evaluate(() => (window as unknown as { heard: string[] }).heard);
  expect(heard.filter((text) => text.includes("Resumed 1 watch."))).toHaveLength(1);
  expect(new Set(heard).size).toBe(1);
});
