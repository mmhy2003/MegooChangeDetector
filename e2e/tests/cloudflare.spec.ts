import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

import { checkScreen } from "./screens.ts";
import { readWatch, signUp } from "./testsite.ts";
import { SIZES } from "../sizes.ts";

const SITE = "http://testsite:8000";

test.use({ viewport: SIZES["280"], hasTouch: true });
test.setTimeout(240_000);
test.beforeEach(({ page }) => signUp(page));

const post = async (path: string, body: object) => {
  const response = await fetch(SITE + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  expect(response.status).toBe(204);
};

/** A page of the test site behind its pretend Cloudflare. */
async function gated(mode: string, text = "14 January") {
  const name = randomUUID();
  await post("/control/page", { name, html: `<title>Order</title><h1>Order</h1><p id="date">${text}</p>` });
  await post("/control/challenge", { name, mode });
  return { name, url: `${SITE}/gate/${name}/page/${name}`, start: `${SITE}/gate/${name}` };
}

async function add(page: Page, url: string, more = {}) {
  const areas = [{ name: "Date", selector: "#date" }];
  const response = await page.request.post("/api/watches", { data: { url, name: "Order", areas, ...more } });
  expect(response.status()).toBe(201);
  const { id } = await response.json();
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 90_000 }).not.toBeNull();
  return id as string;
}

for (const [mode, by] of [["passes", false], ["same_browser_only", true]] as const) {
  test(`a challenged page is picked from and watched (${mode})`, async ({ page }) => {
    const { url } = await gated(mode);
    await page.goto("/watches/new");
    await page.getByLabel("Page", { exact: true }).fill(url);
    await page.getByRole("button", { name: "Load page" }).click();
    await expect(page.getByRole("img", { name: "The page" })).toBeVisible({ timeout: 90_000 });
    await page.getByLabel("Find on the page").fill("14 January");
    await page.getByRole("button", { name: /14 January/ }).first().click();
    await page.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("button", { name: "Done" }).click();
    await page.getByRole("button", { name: "Start watching" }).click();
    await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
    await expect(page.getByText("14 January")).toBeVisible({ timeout: 90_000 });
    await expect(page.getByText("Read with FlareSolverr.")).toHaveCount(by ? 1 : 0);
  });
}

test("a site that never lets us in shows one problem, and offers to sign in if there's a login", async ({ page }) => {
  const { url, start } = await gated("never");
  const id = await add(page, url);
  await page.goto(`/watches/${id}`);
  await expect(page.getByText("Blocked by Cloudflare")).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in again" })).toHaveCount(0);
  for (const size of Object.values(SIZES)) {
    await page.setViewportSize(size);
    await checkScreen(page);
  }
});

test("a site that blocks a login offers to sign in again", async ({ page }) => {
  const { url, name, start } = await gated("off");
  const { id: login } = await (await page.request.post("/api/logins", { data: { name: "Shop", sign_in_url: `${start}/cookie/login` } })).json();
  await signIn(page, login);
  const id = await add(page, url, { login_id: login });
  await post("/control/challenge", { name, mode: "never" });
  await page.request.post(`/api/watches/${id}/check`);
  await page.goto(`/watches/${id}`);
  await expect(page.getByText("Blocked by Cloudflare")).toBeVisible({ timeout: 150_000 }); // by itself
  await expect(page.getByText("Passing the check yourself while signing in can help.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in again" })).toHaveAttribute("href", new RegExp(`/logins/${login}/sign-in`));
  await checkScreen(page);
});

/** Through the login browser, with taps. */
async function signIn(page: Page, login: string) {
  await page.goto(`/logins/${login}/sign-in`);
  await expect(page.getByTestId("address")).toContainText("/cookie/login", { timeout: 40_000 });
  await expect(page.getByRole("button", { name: "Save session" })).toBeEnabled({ timeout: 40_000 });
  await page.waitForTimeout(1500);
  await fillIn(page);
}

async function fillIn(page: Page) {
  const box = (await page.getByRole("button", { name: /^The site/ }).boundingBox())!;
  await page.touchscreen.tap(box.x + box.width / 2, box.y + 132);
  await page.keyboard.type(`demo-${randomUUID().slice(0, 8)}`);
  await page.waitForTimeout(300);
  await page.touchscreen.tap(box.x + box.width / 2, box.y + 226);
  await expect(page.getByLabel("Type into the site")).toHaveAttribute("type", "password");
  await page.keyboard.type("correct horse");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("address")).toContainText("/cookie/orders", { timeout: 20_000 });
  await page.getByRole("button", { name: "Save session" }).click();
  await expect(page.getByText(/^Signed in\./)).toBeVisible({ timeout: 90_000 });
}

test("signing in to a site behind a challenge", async ({ page }) => {
  const { start } = await gated("passes");
  const { id } = await (await page.request.post("/api/logins", { data: { name: "Shop", sign_in_url: `${start}/cookie/login` } })).json();
  await page.goto(`/logins/${id}/sign-in`);
  await expect(page.getByText("Passing Cloudflare's check…")).toBeVisible({ timeout: 40_000 });
  await expect(page.getByText("Passing Cloudflare's check…")).toHaveCount(0, { timeout: 90_000 });
  await expect(page.getByTestId("address")).toContainText("/cookie/login");
  await page.waitForTimeout(1500);
  await fillIn(page);
});

test("Settings says that it's ready", async ({ page }) => {
  await page.goto("/settings/cloudflare");
  const line = page.getByRole("region", { name: "Cloudflare" });
  await expect(line).toContainText("FlareSolverr is on.");
  await line.scrollIntoViewIfNeeded();
  await checkScreen(page);
});
