import { expect, test } from "@playwright/test";

import { check, readWatch, signUp, WatchedApi } from "./testsite.ts";

test.setTimeout(90_000);

test("without the browser, an API is chosen from, checked and alerted about", async ({ page }) => {
  await signUp(page);
  const api = new WatchedApi();
  await api.answers({ json: { price: 5 } });
  await page.goto("/watches/new");
  await page.getByRole("radio", { name: "API" }).check();
  await page.getByLabel("Address", { exact: true }).fill(api.url);
  await page.getByRole("button", { name: "Fetch" }).click();
  await page.getByRole("treeitem", { name: "price, 5" }).click();
  await page.getByRole("button", { name: "Done" }).click();
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  const id = page.url().split("/").pop()!;
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 30_000 }).not.toBeNull();
  await api.answers({ json: { price: 6 } });
  await check(page, id);
  await page.goto("/");
  await expect(page.getByRole("link", { name: /price: 5 → 6/ })).toBeVisible();
});
