import { expect, test } from "@playwright/test";

import { bmp, check, readWatch, signUp, WatchedApi, WatchedMedia } from "./testsite.ts";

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

test("without the browser, pictures are compared", async ({ page }) => {
  await signUp(page);
  const [api, media] = [new WatchedApi(), new WatchedMedia()];
  await media.is({ type: "image/bmp" }, bmp(220, 30, 30));
  await api.answers({ json: { avatar: `${media.url}/a.bmp` } });
  const areas = [{ name: "avatar", selector: null, path: [{ name: "avatar" }], show_as: "picture", rule: "replaced" }];
  const { id } = await (await page.request.post("/api/watches", { data: { kind: "api", url: api.url, areas } })).json();
  await expect.poll(async () => (await readWatch(page, id)).areas[0].picture_id, { timeout: 30_000 }).not.toBeNull();
  await media.is({ type: "image/bmp" }, bmp(30, 30, 220));
  await check(page, id);
  await page.goto("/");
  await expect(page.getByRole("link", { name: /avatar is different/ })).toBeVisible();
});
