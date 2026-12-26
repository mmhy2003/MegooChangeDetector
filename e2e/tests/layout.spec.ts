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
  else expect(menu).toMatchObject({ x: 0, y: 0, width: 224, height });
});

test("skip to content works", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(page.locator("#content")).toBeFocused();
});
