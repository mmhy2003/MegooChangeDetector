import { expect, test, type Page } from "@playwright/test";

import { checkScreen, watchForErrors } from "./screens.ts";
import { chooser, done, order, parts as areas, pick, signUp, tapOn, WatchedPage } from "./testsite.ts";
import { SIZES } from "../sizes.ts";

test.beforeEach(({ page }) => signUp(page));
test.setTimeout(60_000);

async function load(page: Page, url: string) {
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill(url);
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(page.getByText("Opening the page…")).toBeVisible();
}

const picture = (page: Page) => page.getByRole("img", { name: "The page" });

test("watch part of a page by tapping it", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const errors = watchForErrors(page);
  await load(page, site.url);
  await expect(picture(page)).toBeVisible({ timeout: 30_000 });
  await tapOn(page, "14 January");
  await expect(page.getByText("Selected: 14 January")).toBeVisible();
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click();
  await done(page);
  await expect(areas(page)).toHaveCount(1);
  await expect(areas(page).getByLabel("Name")).toHaveValue("Delivery date");
  await expect(areas(page)).toContainText("14 January");
  await page.getByRole("button", { name: "Start watching" }).click();

  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { name: "Order 4821", level: 1 })).toBeVisible();
  // It fills in by itself, once the first check is done.
  await expect(page.getByText("14 January")).toBeVisible({ timeout: 30_000 });
  expect(errors).toEqual([]);
});

test("watch part of a page with the keyboard only", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).focus();
  await page.keyboard.type(site.url);
  await page.keyboard.press("Enter");
  await expect(picture(page)).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("Find on the page").focus();
  await page.keyboard.type("january");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "14 January", exact: true })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Selected: 14 January")).toBeVisible();
  await chooser(page).getByRole("button", { name: "Add", exact: true }).press("Enter");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Start watching" }).press("Enter");
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
});

test("larger and smaller change the selection", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  await load(page, site.url);
  await expect(picture(page)).toBeVisible({ timeout: 30_000 });
  await tapOn(page, "14 January");
  await expect(page.getByRole("button", { name: "Smaller" })).toBeDisabled();
  await page.getByRole("button", { name: "Larger" }).click();
  await expect(page.getByText("Selected: Delivery date: 14 January")).toBeVisible();
  await page.getByRole("button", { name: "Smaller" }).click();
  await expect(page.getByText("Selected: 14 January")).toBeVisible();
});

test("a page that doesn't load says why and keeps the address", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows("", { status: 404 });
  await load(page, site.url);
  await expect(page.getByRole("alert").filter({ hasText: "The page is gone" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByLabel("Page", { exact: true })).toHaveValue(site.url);
  await site.shows(order("14 January"));
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(picture(page)).toBeVisible({ timeout: 30_000 });
});

test("an address that can't be one is refused straight away", async ({ page }) => {
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill("javascript:alert(1)");
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "That isn't the address of a web page." })).toBeVisible();
});

test("folding keeps the selection", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  await page.setViewportSize(SIZES["720"]);
  await load(page, site.url);
  await expect(picture(page)).toBeVisible({ timeout: 30_000 });
  await pick(page, "14 January");
  await done(page);
  await areas(page).getByLabel("Name").fill("When it comes");
  await page.getByRole("button", { name: "Choose parts" }).click();
  await tapOn(page, "Status");
  await page.setViewportSize(SIZES["280"]);
  await expect(page.getByText("Selected: Status")).toBeVisible();
  await done(page);
  await expect(page.getByLabel("Page", { exact: true })).toHaveValue(site.url);
  await expect(areas(page).getByLabel("Name")).toHaveValue("When it comes");
});

test("watch the whole page, with other settings", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  await load(page, site.url);
  await expect(picture(page)).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Whole page" }).click();
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click();
  await done(page);
  await expect(areas(page).getByLabel("Name")).toHaveValue("Whole page");
  await page.getByText("More options").click();
  await page.getByLabel("Name of the watch").fill("My order");
  await page.getByLabel("Check every").fill("2");
  await page.getByLabel("Unit").selectOption("days");
  await page.getByLabel("From", { exact: true }).fill("08:00");
  await page.getByLabel("Until", { exact: true }).fill("18:00");
  await page.getByLabel("Monday").check();
  await page.getByLabel("Tags").fill("Work, orders");
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  const id = page.url().split("/").at(-1);
  expect(await (await page.request.get(`/api/watches/${id}`)).json()).toMatchObject({
    name: "My order",
    every_minutes: 2880,
    active_from: "08:00",
    active_to: "18:00",
    active_days: [0],
    tags: ["Work", "orders"],
  });
});

test("experts can type a selector", async ({ page }) => {
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill("https://example.com");
  await page.getByText("More options").click();
  await page.getByLabel("CSS selector or XPath").fill("//h1");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(areas(page)).toContainText("//h1");
  await page.getByRole("button", { name: "Remove Area 1" }).click();
  await expect(areas(page)).toHaveCount(0);
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Choose at least one part of the page." })).toBeVisible();
});

test("a page longer than the picture says so", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(`<div style="height:11000px">top</div><p>bottom</p>`);
  await load(page, site.url);
  await expect(page.getByText("This page is longer than shown.")).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("Find on the page").fill("bottom");
  await page.getByRole("button", { name: "bottom" }).click();
  await expect(page.getByText("Selected: bottom")).toBeVisible();
});

test("the new watch screen is right at every size", async ({ page }) => {
  test.setTimeout(120_000);
  const site = new WatchedPage();
  await site.shows(order("14 January") + `<p>${"unbreakable".repeat(40)}</p>`);
  const errors = watchForErrors(page);
  await page.goto("/watches/new");
  for (const viewport of Object.values(SIZES)) {
    await page.setViewportSize(viewport);
    await checkScreen(page);
  }
  await page.getByLabel("Page", { exact: true }).fill(site.url);
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(picture(page)).toBeVisible({ timeout: 30_000 });
  await pick(page, "14 January");
  await done(page);
  await page.getByText("More options").click();
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const viewport of Object.values(SIZES)) {
      await page.setViewportSize(viewport);
      await checkScreen(page);
    }
  }
  expect(errors).toEqual([]);
});
