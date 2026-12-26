import { expect, test } from "@playwright/test";

import { SIZES } from "../sizes.ts";

test("says when the server isn't answering", async ({ page }) => {
  await page.setViewportSize(SIZES["280"]);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "The server isn't answering" })).toBeVisible();
  const button = page.getByRole("button", { name: "Try again" });
  await button.click();
  await expect(button).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(280);
});
