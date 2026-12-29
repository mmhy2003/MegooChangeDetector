import { readFileSync } from "node:fs";
import { expect, test, type Locator } from "@playwright/test";

import { checkScreen, restyle, watchForErrors } from "./screens.ts";
import { bmp, WatchedApi, WatchedMedia } from "./testsite.ts";
import { ALL_SIZES, SHOWN, SIGNED_IN, type Shown } from "../sizes.ts";

/** Every page.tsx of the frontend. scripts/test.sh compares this list with the files. */
const SCREENS: Record<string, (shown: Shown) => string[]> = {
  "(account)/setup/page.tsx": () => [], // only without an account, see setup-screen.spec.ts
  "(account)/sign-in/page.tsx": () => ["/sign-in"],
  "(app)/(changes)/page.tsx": () => ["/"],
  "(app)/(changes)/changes/[id]/page.tsx": ({ change, lookDifferent }) => [`/changes/${change}`, `/changes/${lookDifferent}`],
  "(app)/(changes)/changes/ignored/page.tsx": () => ["/changes/ignored"],
  "(app)/[...missing]/page.tsx": () => ["/nothing/here"],
  "(app)/logins/[id]/page.tsx": ({ login }) => [`/logins/${login}`],
  "(app)/logins/new/page.tsx": () => ["/logins/new"],
  "(app)/logins/page.tsx": () => ["/logins"],
  "(app)/settings/account/page.tsx": () => ["/settings/account"],
  "(app)/settings/ai/page.tsx": () => ["/settings/ai"],
  "(app)/settings/alerts/page.tsx": () => ["/settings/alerts"],
  "(app)/settings/cloudflare/page.tsx": () => ["/settings/cloudflare"],
  "(app)/settings/general/page.tsx": () => ["/settings/general"],
  "(app)/settings/page.tsx": () => ["/settings"],
  "(app)/watches/[id]/edit/page.tsx": ({ arabic, looks, api }) => [`/watches/${arabic}/edit`, `/watches/${looks}/edit`, `/watches/${api}/edit`],
  "(app)/watches/[id]/page.tsx": ({ long, arabic, looks, api }) => [`/watches/${long}`, `/watches/${arabic}`, `/watches/${looks}`, `/watches/${api}`],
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
      // Without transitions, or a colour could be measured halfway to the next one.
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      const errors = watchForErrors(page);
      for (const path of paths(shown())) {
        await page.goto(path);
        for (const [size, viewport] of Object.entries(ALL_SIZES)) {
          await test.step(`${path} at ${size}`, async () => {
            await page.setViewportSize(viewport);
            await checkScreen(page, { largeText: viewport.width <= 390, strict: true });
          });
        }
        if (file.startsWith("(app)")) {
          await test.step(`${path}, collapsed`, async () => {
            await context.addCookies([{ name: "narrow-menu", value: "1", url: "http://localhost" }]);
            await page.setViewportSize(ALL_SIZES["1280"]);
            await page.reload();
            await expect(page.locator('[data-menu="narrow"]')).toHaveCount(1);
            await checkScreen(page, { strict: true });
            await context.clearCookies({ name: "narrow-menu" });
          });
        }
      }
      // The browser itself notes an address that doesn't exist, and a picture that doesn't load (409).
      expect(errors.filter((error) => !/\b(404|409)\b/.test(error))).toEqual([]);
    });
  }
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`asking an API and choosing in its answer, ${colorScheme}`, async ({ page }) => {
    test.setTimeout(420_000); // four screens at every size
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const LONG = "Donaudampfschifffahrtselektrizitätenhauptbetriebswerkbauunterbeamtengesellschaft";
    const deep = (level: number): object => (level ? { [`level ${level}`]: deep(level - 1) } : { [LONG]: `${LONG} ${LONG}` });
    const api = new WatchedApi();
    const orders = Array.from({ length: 60 }, (_, i) => ({ id: `${LONG}${i}`, state: "موعد تسليم الطلب", ...deep(6) }));
    const [picture, video] = [new WatchedMedia(), new WatchedMedia()];
    await picture.is({ type: "image/bmp" }, bmp(200, 90, 20));
    await video.is({ type: "video/webm" });
    await api.answers({ json: { error: LONG }, status: 401 }, { json: { [LONG]: 12.5, picture: `${picture.url}/a.bmp`, video: `${video.url}/b.webm`, orders } });
    const errors = watchForErrors(page);
    const atEverySize = async (what: string) => {
      for (const [size, viewport] of Object.entries(ALL_SIZES)) {
        await test.step(`${what} at ${size}`, async () => {
          await page.setViewportSize(viewport);
          await checkScreen(page, { largeText: viewport.width <= 390, strict: true });
        });
      }
    };
    await page.goto("/watches/new");
    await page.getByRole("radio", { name: "API" }).check();
    await page.getByLabel("Address", { exact: true }).fill(`${api.url}?api_key=x`);
    await page.getByRole("button", { name: "Fetch" }).click();
    await expect(page.getByLabel("What the API said")).toBeVisible();
    await page.getByLabel("Method").selectOption("POST");
    await page.getByRole("button", { name: "Add header" }).click();
    await page.getByRole("group", { name: "Headers" }).getByLabel("Name").fill(LONG.replace("ä", "ae"));
    await atEverySize("the request");
    await page.getByRole("group", { name: "Headers" }).getByRole("textbox", { name: /^Value/ }).fill("x");
    await page.getByRole("button", { name: "Fetch" }).click();
    const row = (name: string | RegExp) => page.getByRole("treeitem", { name });
    await row(new RegExp(`^${LONG}, 12.5`)).click();
    await row(/^picture/).press(" ");
    await row(/^video/).press(" ");
    for (let level = 6; level > 0; level--) await row(`level ${level}, 1 value`).first().click();
    await row(new RegExp(`^${LONG}, ${LONG}`)).click(); // opens it
    await row(new RegExp(`^${LONG}, ${LONG}`)).press(" ");
    await atEverySize("choosing");
    await page.getByRole("searchbox").fill("level");
    await atEverySize("searching");
    await page.getByRole("button", { name: "Done" }).click();
    await page.getByLabel("Tell me when").first().selectOption("it falls below");
    await atEverySize("the values");
    await page.getByLabel("Number").fill("5");
    await page.getByRole("button", { name: "Start watching" }).click();
    await expect(page.getByRole("img", { name: /as it was last$/ })).toBeVisible({ timeout: 30_000 });
    await page.getByRole("button", { name: /^Play/ }).click();
    await expect(page.locator("video")).toBeVisible();
    await atEverySize("playing");
    expect(errors).toEqual([]);
  });
}

test("titles say what's open", async ({ page }) => {
  const { long, arabic, change, login } = shown();
  const titles: [string, RegExp][] = [
    ["/", /^Changes · Change Detector$/],
    [`/watches/${long}`, /^Donaudampf.* · Change Detector$/],
    [`/watches/${arabic}/edit`, /^Edit موعد.* · Change Detector$/],
    [`/changes/${change}`, /فبراير.* · Change Detector$/],
    [`/logins/${login}`, /^Donaudampf.* · Change Detector$/],
    ["/settings/alerts", /^Alerts · Change Detector$/],
    ["/nothing/here", /^This page doesn't exist · Change Detector$/],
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
  const focusable: [string, Locator[]][] = [
    ["/settings/account", [page.getByRole("button", { name: "Change password" }), page.getByLabel("Current password"), page.getByRole("link", { name: "Watches" })]],
    ["/settings", [page.getByRole("link", { name: /^Alerts/ })]],
    ["/settings/general", [page.getByRole("radio", { name: "Device" }), page.getByLabel("Time zone")]],
  ];
  for (const [path, controls] of focusable) {
    await page.goto(path);
    for (const control of controls) {
      await page.keyboard.press("Tab"); // so that the browser knows it's about the keyboard
      await control.focus();
      const outline = await control.evaluate((e) => [e, e.closest("label")].some((x) => x && getComputedStyle(x).outlineStyle !== "none" && getComputedStyle(x).outlineWidth !== "0px"));
      expect(outline, String(control)).toBe(true);
    }
  }
  await page.goto("/settings");
  const dot = page.getByText("Needs you").first().locator("..");
  expect(await dot.evaluate((e) => getComputedStyle(e).borderTopStyle)).toBe("solid"); // a background would be gone
  await page.goto("/settings/general");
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
  await page.goto("/");
  await page.evaluate(() => {
    const times: number[] = ((window as unknown as { times: number[] }).times = []);
    document.addEventListener("animationstart", ({ target }) => times.push(parseFloat(getComputedStyle(target as Element).animationDuration)));
  });
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Watches" }).click();
  const times = () => page.evaluate(() => (window as unknown as { times: number[] }).times);
  await expect.poll(async () => (await times()).length).toBe(2);
  expect(Math.max(...(await times())), "seconds").toBeLessThan(0.001);
});
