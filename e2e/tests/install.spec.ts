import { expect, test, type Page } from "@playwright/test";

import { reset, setupCode } from "./database.ts";
import { checkScreen } from "./screens.ts";

test.beforeEach(async ({ page }) => {
  await reset();
  const data = { code: setupCode(), password: "correct horse battery", timezone: "UTC" };
  expect((await page.request.post("/api/account/setup", { data })).status()).toBe(201);
});

async function openWithServiceWorker(page: Page, path = "/") {
  await page.goto(path);
  await page.evaluate(() => navigator.serviceWorker.ready);
  await expect.poll(() => page.evaluate(() => navigator.serviceWorker.controller?.scriptURL)).toContain("/sw.js");
}

test("the manifest has what phones need", async ({ page, request }) => {
  await page.goto("/");
  const address = await page.locator('link[rel="manifest"]').getAttribute("href");
  const manifest = await (await request.get(address!)).json();
  expect(manifest).toMatchObject({
    id: "/",
    start_url: "/",
    name: "Change Detector",
    short_name: "Detector",
    display: "standalone",
    background_color: "#F4F7F7",
  });
  expect(manifest).not.toHaveProperty("orientation");
  expect(manifest.icons.map((icon: { purpose?: string }) => icon.purpose ?? "any").sort()).toEqual([
    "any", "any", "maskable", "monochrome",
  ]);

  const apple = await page.locator('link[rel="apple-touch-icon"]').getAttribute("href");
  for (const { src, sizes } of [...manifest.icons, { src: apple, sizes: "180x180" }]) {
    const png = await (await request.get(src)).body();
    expect(png.subarray(1, 4).toString(), src).toBe("PNG");
    expect(`${png.readUInt32BE(16)}x${png.readUInt32BE(20)}`, src).toBe(sizes);
  }
});

test("offline, the app says so, and comes back by itself", async ({ page, context }) => {
  await openWithServiceWorker(page, "/watches");
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByRole("heading", { name: "You're offline" })).toBeVisible();
  await checkScreen(page);
  await context.setOffline(false);
  await expect(page.getByRole("heading", { name: "Watches", level: 1 })).toBeVisible();
});

test("a server that can't be reached isn't called being offline", async ({ page }) => {
  // The usual case for an app at home, once you've left the house.
  await page.addInitScript(() => Object.defineProperty(navigator, "onLine", { get: () => true }));
  await page.goto("/offline.html");
  await expect(page.getByRole("heading", { name: "Can't reach Change Detector" })).toBeVisible();
});

test("no page content is stored", async ({ page }) => {
  await openWithServiceWorker(page);
  for (const path of ["/", "/watches", "/logins", "/settings"]) await page.goto(path);
  const stored = await page.evaluate(async () => {
    const requests = await Promise.all((await caches.keys()).map(async (name) => (await caches.open(name)).keys()));
    return requests.flat().map((request) => new URL(request.url).pathname);
  });
  expect(stored).toEqual(["/offline.html"]);
});

test("phones look for a new service worker every time", async ({ request }) => {
  expect((await request.get("/sw.js")).headers()["cache-control"]).toBe("no-cache");
});

test("over plain http the app works without a service worker", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
  page.on("pageerror", (error) => problems.push(error.message));
  await page.goto("http://caddy/");
  await expect(page).toHaveURL("http://caddy/sign-in?next=%2F");
  await page.getByLabel("Password", { exact: true }).fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Changes", level: 1 })).toBeVisible();
  expect(problems).toEqual([]);
});
