import { expect, test, type Page } from "@playwright/test";

import { addChanges, setFoundAt } from "./database.ts";
import { checkScreen, watchForErrors } from "./screens.ts";
import { addWatch, check, order, signUp, WatchedPage } from "./testsite.ts";
import { SIZES } from "../sizes.ts";

test.beforeEach(({ page }) => signUp(page));
test.setTimeout(90_000);

const list = (page: Page) => page.getByRole("region", { name: "All changes" });
const entry = (page: Page, text: string | RegExp) => list(page).getByRole("link", { name: text });

/** A watch whose page has changed once. */
async function changed(page: Page, before = "14 January", after = "2 February", settings = {}) {
  const site = new WatchedPage();
  await site.shows(order(before));
  const id = await addWatch(page, site, settings);
  await site.shows(order(after));
  await check(page, id);
  return { site, id };
}

test("a change on the page appears on the home screen by itself", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const id = await addWatch(page, site);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "No changes yet" })).toBeVisible();
  await site.shows(order("2 February"));
  await page.request.post(`/api/watches/${id}/check`);
  await expect(entry(page, /Delivery date: 14 January → 2 February/)).toBeVisible({ timeout: 15_000 });
  await expect(list(page).getByRole("heading", { name: "Today" })).toBeVisible();
  await expect(list(page).locator("mark")).toHaveText("2 February");
});

test("what happens while the page is still opening isn't missed", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const id = await addWatch(page, site);
  let connect = () => {};
  const mayConnect = new Promise<void>((resolve) => (connect = resolve));
  await page.route("**/api/events", async (route) => {
    await mayConnect;
    await route.continue();
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "No changes yet" })).toBeVisible();
  await site.shows(order("2 February"));
  await check(page, id);
  connect();
  await expect(entry(page, /14 January → 2 February/)).toBeVisible();
});

test("on a slow phone, a tap right after opening the app isn't lost", async ({ page }) => {
  await changed(page);
  const phone = await page.context().newCDPSession(page);
  await phone.send("Emulation.setCPUThrottlingRate", { rate: 5 });
  await page.goto("/");
  // At once, so without waiting for anything else: nothing may appear above it and move it away.
  await entry(page, /14 January → 2 February/).click();
  await expect(page).toHaveURL(/\/changes\/[0-9a-f-]{36}$/);
});

test("the change shows before, after and pictures with the area marked", async ({ page }) => {
  const { site } = await changed(page);
  await page.goto("/");
  await entry(page, /14 January → 2 February/).click();
  await expect(page).toHaveURL(/\/changes\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1, name: "Delivery date: 14 January → 2 February" })).toBeVisible();
  await expect(page.locator("del")).toHaveText("14 January");
  await expect(page.locator("ins")).toHaveText("2 February");
  await expect(page.getByRole("link", { name: "Open page" })).toHaveAttribute("href", site.url);

  const picture = page.getByRole("img", { name: "The page after the change" });
  await expect(picture).toBeVisible();
  expect(await picture.evaluate((image: HTMLImageElement) => image.decode().then(() => image.naturalWidth))).toBe(1280);
  await expect(page.locator("svg rect[data-area]")).toHaveCount(1);
  await page.getByRole("radio", { name: "Before" }).check({ force: true });
  await expect(page.getByRole("img", { name: "The page before the change" })).toBeVisible();
});

test("opening marks as read, and so does Mark all as read", async ({ page }) => {
  await changed(page);
  await changed(page, "a", "b", { name: "Other" });
  await page.goto("/");
  await expect(list(page).getByText("Unread")).toHaveCount(2);
  await entry(page, /14 January → 2 February/).click();
  await expect(page.getByRole("heading", { level: 1, name: /14 January/ })).toBeVisible();
  await page.goBack();
  await expect(list(page).getByText("Unread")).toHaveCount(1);
  await page.getByRole("button", { name: "Mark all as read" }).click();
  await expect(list(page).getByText("Unread")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Mark all as read" })).toHaveCount(0);
});

test("folding keeps the open change", async ({ page }) => {
  await changed(page);
  await page.setViewportSize(SIZES["720"]);
  await page.goto("/");
  await entry(page, /14 January → 2 February/).click();
  const title = page.getByRole("heading", { level: 1, name: /14 January → 2 February/ });
  await expect(title).toBeVisible();
  await expect(list(page)).toBeVisible();
  await page.setViewportSize(SIZES["280"]);
  await expect(title).toBeVisible();
  await expect(list(page)).toBeHidden();
  await page.getByRole("link", { name: "Back" }).click();
  await expect(list(page)).toBeVisible();
  await page.setViewportSize(SIZES["720"]);
  await expect(page.getByText("Choose a change to see it here.")).toBeVisible();
});

test("a problem appears on top after three failed checks, and goes when it's solved", async ({ page }) => {
  const { site, id } = await changed(page);
  await site.shows("", { status: 503 });
  await check(page, id);
  await check(page, id);
  await page.goto("/");
  await expect(entry(page, /14 January/)).toBeVisible();
  await expect(page.getByText("The site has a problem (503)")).toHaveCount(0);
  await check(page, id);
  await expect(page.getByText("The site has a problem (503)")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("link", { name: "See the watch" })).toHaveAttribute("href", `/watches/${id}`);
  await site.shows(order("2 February"));
  await check(page, id);
  await expect(page.getByText("The site has a problem (503)")).toHaveCount(0, { timeout: 15_000 });
});

test("older changes load, and going back keeps the place", async ({ page }) => {
  const { id } = await changed(page);
  await addChanges(id, 120);
  for (const size of ["390", "720"] as const) {
    await page.setViewportSize(SIZES[size]);
    await page.goto("/");
    await expect(entry(page, /^Order 4821/)).toHaveCount(50);
    await page.getByRole("button", { name: "Show older" }).click();
    await expect(entry(page, /^Order 4821/)).toHaveCount(100);
    await page.getByRole("button", { name: "Show older" }).click();
    await expect(entry(page, /^Order 4821/)).toHaveCount(121);
    await expect(page.getByRole("button", { name: "Show older" })).toHaveCount(0);
    if (size === "720") {
      // Each pane scrolls by itself, and the page around them doesn't.
      expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBe(SIZES["720"].height);
    }
    const far = entry(page, /Number: 0 → 110\b/);
    await far.scrollIntoViewIfNeeded();
    await far.click();
    await expect(page.getByRole("heading", { level: 1, name: "Number: 0 → 110" })).toBeVisible();
    await page.goBack();
    await expect(far).toBeInViewport();
  }
});

test("times and days follow the account's time zone", async ({ page }) => {
  const { id } = await changed(page);
  await setFoundAt(id, "2025-12-31T22:30:00Z"); // 23:30 in Paris, and next year in Tokyo
  await page.goto("/");
  await expect(list(page).getByRole("heading", { name: "Wednesday 31 December 2025" })).toBeVisible();
  await expect(entry(page, /23:30/)).toBeVisible();
  await page.request.patch("/api/account", { data: { timezone: "Asia/Tokyo" } });
  await page.reload();
  await expect(list(page).getByRole("heading", { name: /^Thursday 1 January/ })).toBeVisible();
  await expect(entry(page, /07:30/)).toBeVisible();
});

test("times follow the time format", async ({ page }) => {
  const { id } = await changed(page);
  await page.request.patch(`/api/watches/${id}`, { data: { active_from: "08:00", active_to: "18:00" } });
  await page.goto("/settings/general");
  const format = page.getByLabel("Time format");
  await expect(format).toHaveValue("24h");
  await expect(format.locator("option")).toHaveText(["24 hours (16:30)", "AM/PM (4:30 PM)"]);
  await format.selectOption("AM/PM (4:30 PM)");
  await expect(page.getByText("Saved")).toBeVisible();
  await page.reload();
  await expect(format).toHaveValue("12h");
  const { changes } = await (await page.request.get("/api/changes")).json();
  for (const path of ["/", `/changes/${changes[0].id}`, "/watches", `/watches/${id}`]) {
    await page.goto(path);
    const main = page.getByRole("main");
    await expect(main).toContainText(/\b\d{1,2}:\d\d\s[AP]M/);
    expect(await main.innerText(), path).not.toMatch(/\b\d\d:\d\d\b(?!\s[AP]M)/);
  }
  await expect(page.getByText("from 8:00 AM to 6:00 PM")).toBeVisible();
});

test("Arabic text reads right to left inside its own part", async ({ page }) => {
  await changed(page, "موعد التسليم ١٤ يناير", "موعد التسليم ٢ فبراير");
  await page.goto("/");
  await entry(page, /فبراير/).click();
  const after = page.locator("ins").locator("xpath=ancestor::*[@dir][1]");
  await expect(after).toHaveCSS("direction", "rtl");
  await expect(page.locator("html")).toHaveCSS("direction", "ltr");
});

test("watched text is never run as HTML", async ({ page }) => {
  const errors = watchForErrors(page);
  await changed(page, "a", "&lt;img src=x onerror=alert(1)&gt;&lt;script&gt;alert(2)&lt;/script&gt;");
  await page.goto("/");
  await entry(page, /onerror/).click();
  await expect(page.locator("ins")).toContainText("<img src=x onerror=alert(1)>");
  await expect(page.locator("ins img")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("choosing how long pictures are kept", async ({ page }) => {
  await page.goto("/settings/general");
  await expect(page.getByLabel("Keep pictures for")).toHaveValue("90");
  await page.getByLabel("Keep pictures for").selectOption("1 year");
  await expect(page.getByText("Saved")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Keep pictures for")).toHaveValue("365");
});

test("the changes screens are right at every size", async ({ page }) => {
  test.setTimeout(180_000);
  const long = "unbreakable".repeat(20);
  const { site, id } = await changed(page, long, `${long}2`, { name: long.slice(0, 100) });
  await addChanges(id, 5);
  await site.shows("", { status: 503 });
  for (let i = 0; i < 3; i++) await check(page, id);
  const errors = watchForErrors(page);
  await page.goto("/");
  const address = await entry(page, /unbreakable.*changed/).getAttribute("href");
  for (const path of ["/", address!]) {
    await page.goto(path);
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      for (const viewport of Object.values(SIZES)) {
        await page.setViewportSize(viewport);
        await checkScreen(page);
      }
    }
  }
  expect(errors).toEqual([]);
});

test("a price above the limit is on the ignored list, with the reason and a way to change it", async ({ page }) => {
  const limit = { areas: [{ name: "Price", selector: "#order b", rule: "below", wanted: "45" }] };
  const { site, id } = await changed(page, "€50", "€48", limit);
  await page.goto("/");
  await page.getByRole("link", { name: "1 change ignored this week" }).click();
  await expect(page.getByRole("heading", { name: "Ignored changes" })).toBeVisible();
  await page.getByRole("link", { name: /Price: €50 → €48.*€48 isn't below 45/s }).click();
  await expect(page.getByText("You weren't told, because €48 isn't below 45.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Should have told me" })).toHaveCount(0);
  await checkScreen(page);
  await page.goto(`/watches/${id}`);
  await expect(page.getByRole("link", { name: /€50 → €48.*ignored/s })).toBeVisible();

  await site.shows(order("€44"));
  await check(page, id);
  await page.goto("/");
  await expect(entry(page, /Price: €48 → €44, below 45/)).toBeVisible();
  await entry(page, /Price: €48 → €44, below 45/).click();
  await expect(page.getByText("You weren't told")).toHaveCount(0);
  await page.goto("/watches");
  await expect(page.getByText(/was €48/)).toBeVisible();
});

test("something new in a list is told without what was there before", async ({ page }) => {
  const site = new WatchedPage();
  const flats = (...names: string[]) => `<title>Flats</title><h1>Flats</h1><ul>${names.map((name) => `<li>${name}</li>`).join("")}</ul>`;
  await site.shows(flats("Mill Lane 12"));
  const id = await addWatch(page, site, { areas: [{ name: "Flats", selector: "ul", rule: "added" }] });
  await site.shows(flats("Harbour 3", "Mill Lane 12"));
  await check(page, id);
  await page.goto("/watches");
  await expect(page.getByText("Harbour 3")).toBeVisible();
  await expect(page.getByText(/^Changed .*[0-9]$/)).toBeVisible(); // no "was …"
  await page.goto("/");
  await entry(page, "New in Flats: “Harbour 3”").click();
  await expect(page.getByRole("heading", { name: "New in Flats: “Harbour 3”" })).toBeVisible();
  await expect(page.getByRole("term").filter({ hasText: "New" })).toBeVisible();
  await expect(page.getByRole("term").filter({ hasText: "Before" })).toHaveCount(0);
});

test("a picture that is gone is shown in the pictures of the page", async ({ page }) => {
  const site = new WatchedPage();
  const shop = (photo: string) => `<title>Shop</title><main><h1>Shop</h1>${photo}<p>Open</p></main>`;
  await site.shows(shop('<img src="/picture/shoe" width="200" height="200">'));
  const id = await addWatch(page, site, { areas: [{ name: "Photo", selector: "img", rule: "gone" }] });
  await page.goto(`/watches/${id}`);
  await expect(page.getByRole("definition").filter({ hasText: /^There$/ })).toBeVisible();
  await site.shows(shop(""));
  await check(page, id);
  await page.goto("/");
  await entry(page, "Photo is gone").click();
  await expect(page.getByRole("heading", { name: "Photo is gone" })).toBeVisible();
  await expect(page.getByText("Nothing", { exact: true })).toHaveCount(0);
  await page.getByText("Before", { exact: true }).click();
  await expect(page.getByRole("img", { name: "The page before the change" })).toBeVisible();
  await page.goto("/watches");
  await expect(page.getByRole("link", { name: /Order 4821.*Photo is gone/s })).toBeVisible();
});
