import { expect, test } from "@playwright/test";

import { checkScreen, watchForErrors } from "./screens.ts";

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme });
    for (const path of ["/", "/watches", "/logins", "/settings"]) {
      test(`${path} is right`, async ({ page }) => {
        const errors = watchForErrors(page);
        await page.goto(path);
        await expect(page).toHaveURL(path);
        await checkScreen(page);
        expect(errors).toEqual([]);
      });
    }
    test("/sign-in is right", async ({ page, context }) => {
      await context.clearCookies();
      await page.goto("/sign-in");
      await checkScreen(page);
    });
  });
}

test("the menu is where it belongs", async ({ page, viewport }) => {
  await page.goto("/");
  const menu = (await page.getByRole("navigation", { name: "Main" }).boundingBox())!;
  const { width, height } = viewport!;
  if (width < 600) expect(menu).toMatchObject({ x: 0, width, y: height - menu.height });
  else if (width < 1024) expect(menu).toMatchObject({ x: 0, y: 0, width: 80, height });
  else expect(menu).toMatchObject({ x: 0, y: 0, width: 240, height });
});

test("skip to content works", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(page.locator("#content")).toBeFocused();
});

test("settings: the list, and the section beside it or in its place", async ({ page, viewport }) => {
  const wide = viewport!.width >= 600;
  const list = page.getByRole("navigation", { name: "Settings" });
  await page.goto("/settings");
  await expect(list.getByRole("link")).toHaveCount(5);
  await expect(page.getByLabel("Time zone")).toBeVisible({ visible: wide });
  await list.getByRole("link", { name: /^Alerts/ }).click();
  await expect(page).toHaveURL("/settings/alerts");
  await expect(page.getByRole("heading", { name: "Alerts", level: 1 })).toBeVisible();
  await expect(list).toBeVisible({ visible: wide });
  await page.reload();
  await expect(page.getByRole("heading", { name: "Alerts", level: 1 })).toBeVisible();
  if (wide) await page.goBack();
  else await page.getByRole("link", { name: "Back" }).click();
  await expect(page).toHaveURL("/settings");
  await expect(list).toBeVisible();
});

test("the full menu collapses, and stays that way", async ({ page, viewport }) => {
  const menu = page.getByRole("navigation", { name: "Main" });
  const width = async () => (await menu.boundingBox())!.width;
  await page.goto("/");
  if (viewport!.width < 1024) {
    await expect(page.getByRole("button", { name: /(Collapse|Expand) menu/ })).toHaveCount(0);
    return;
  }
  const room = await menu.getByText("Change Detector").evaluate((e) => e.clientWidth - e.scrollWidth);
  expect(room, "room for the name").toBeGreaterThanOrEqual(0);
  await page.getByRole("button", { name: "Collapse menu" }).press("Enter");
  await expect.poll(width).toBe(80);
  await expect(page.getByRole("button", { name: "Expand menu" })).toBeFocused();
  await expect(menu.getByText("Change Detector")).toBeHidden();
  const answer = await page.request.get("/", { headers: { accept: "text/html" } });
  // Safari forgets after a week what a script has stored. So the server stores it again.
  expect(answer.headers()["set-cookie"]).toMatch(/narrow-menu=1; Path=\/;.* Max-Age=31536000;/i);
  const html = await answer.text();
  expect(html).toContain('data-menu="narrow"'); // from the first picture on
  await page.reload();
  expect(await width()).toBe(80);
  await page.setViewportSize({ width: 720, height: 800 });
  await expect(page.getByRole("button", { name: "Expand menu" })).toHaveCount(0);
  // In a low window, all entries can be seen, and the button is still there.
  await page.setViewportSize({ width: 1280, height: 340 });
  await expect(menu.getByRole("link", { name: "Settings" })).toBeInViewport({ ratio: 1 });
  await page.setViewportSize({ width: 1280, height: 320 });
  await expect(menu.getByRole("link", { name: "Settings" })).toBeInViewport({ ratio: 1 });
  await page.getByRole("button", { name: "Expand menu" }).click();
  await expect.poll(width).toBe(240);
  await expect(menu.getByRole("link", { name: "Settings" })).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole("button", { name: "Collapse menu" })).toBeInViewport({ ratio: 1 });
  expect(await menu.evaluate((e) => getComputedStyle(e).overflowX)).toBe("hidden"); // no scrollbar while it opens
});

test("the theme switcher is in the menu where there's room", async ({ page, viewport }) => {
  await page.goto("/settings/general");
  const menu = page.getByRole("navigation", { name: "Main" });
  const inMenu = menu.getByRole("radio", { name: "Dark" });
  if (viewport!.width < 600) return expect(inMenu).toHaveCount(0);
  await inMenu.check();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(page.getByRole("region", { name: "General" }).getByRole("radio", { name: "Dark" })).toBeChecked();
  await expect(menu.getByRole("link", { name: "Settings" })).toBeInViewport({ ratio: 1 });
  await page.setViewportSize({ width: 844, height: 390 }); // a phone held sideways
  await expect(inMenu).toHaveCount(0);
  await expect(menu.getByRole("link", { name: "Settings" })).toBeInViewport({ ratio: 1 });
});

test("menu icons move once when clicked", async ({ page, viewport }) => {
  await page.goto("/");
  await page.evaluate(() => {
    const seen: string[] = ((window as unknown as { seen: string[] }).seen = []);
    document.addEventListener("animationstart", (event) => {
      const link = (event.target as Element).closest("nav[aria-label=Main] a");
      if (link) seen.push(`${link.textContent}: ${event.animationName}`);
    });
  });
  const seen = () => page.evaluate(() => (window as unknown as { seen: string[] }).seen);
  const menu = page.getByRole("navigation", { name: "Main" });
  await menu.getByRole("link", { name: "Watches" }).click();
  await expect(page).toHaveURL("/watches");
  await menu.getByRole("link", { name: "Logins" }).click();
  await menu.getByRole("link", { name: "Settings" }).press("Enter");
  await menu.getByRole("link", { name: "Changes" }).click();
  await expect(page).toHaveURL("/");
  // One for each part that moves: the eye has two, and the sliders three.
  await expect.poll(async () => (await seen()).sort()).toEqual([
    "Changes: draw", "Logins: unlock", "Settings: slide-left", "Settings: slide-right", "Settings: slide-right", "Watches: blink", "Watches: blink",
  ]);
  const draws = async () => (await seen()).filter((what) => what === "Changes: draw").length;
  expect(await draws()).toBe(1);
  await menu.getByRole("link", { name: "Changes" }).click(); // the open page, again
  await expect.poll(draws).toBe(2);
  if (viewport!.width >= 1024) await page.getByRole("button", { name: "Collapse menu" }).click();
  await page.waitForTimeout(400);
  expect(await draws()).toBe(2); // collapsing moves nothing
});
