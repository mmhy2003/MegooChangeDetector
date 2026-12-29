import { expect, test, type Page } from "@playwright/test";

import { checkScreen, watchForErrors } from "./screens.ts";
import { addWatch, check, order, readWatch, signUp, tapOn, WatchedPage } from "./testsite.ts";
import { SIZES } from "../sizes.ts";

test.beforeEach(({ page }) => signUp(page));
test.setTimeout(90_000);

const item = (page: Page, name: string) => page.getByRole("listitem").filter({ hasText: name });

/** Watches that never get checked, for tests about the list itself. */
async function addPaused(page: Page, watches: { name: string; tags?: string[] }[]) {
  for (const watch of watches) {
    const data = { url: "https://example.com/", areas: [{ name: "A", selector: "h1" }], ...watch };
    const { id } = await (await page.request.post("/api/watches", { data })).json();
    await page.request.post(`/api/watches/${id}/pause`);
  }
}

test("an empty list leads to the first watch", async ({ page }) => {
  await page.goto("/watches");
  await expect(page.getByRole("heading", { name: "Nothing to watch yet" })).toBeVisible();
  await page.getByRole("main").getByRole("link", { name: "Add a watch" }).last().click();
  await expect(page).toHaveURL("/watches/new");
});

test("the list shows text, changes and problems as they happen", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const id = await addWatch(page, site);
  await page.goto("/watches");
  await expect(item(page, "Order 4821")).toContainText("14 January");
  await expect(item(page, "Order 4821")).toContainText("No change yet");
  await expect(item(page, "Order 4821")).toContainText(/Checked at \d\d:\d\d/);

  await site.shows(order("2 February"));
  await page.request.post(`/api/watches/${id}/check`);
  await expect(item(page, "Order 4821").locator("mark")).toHaveText("2 February", { timeout: 20_000 });
  await expect(item(page, "Order 4821")).toContainText(/Changed at \d\d:\d\d, was 14 January/);

  await site.shows("", { status: 404 });
  await page.request.post(`/api/watches/${id}/check`);
  await expect(item(page, "Order 4821")).toContainText("The page is gone", { timeout: 20_000 });
});

test("search, filter, open a watch, go back: still filtered", async ({ page }) => {
  await addPaused(page, [
    { name: "Order 1", tags: ["Work"] },
    { name: "Order 2", tags: ["Work"] },
    { name: "Passport", tags: ["Family"] },
    { name: "School", tags: ["Family"] },
    { name: "Rent" },
  ]);
  await page.goto("/watches");
  await expect(page.getByRole("listitem").filter({ hasText: "Paused" })).toHaveCount(5);
  await expect(page.getByLabel("Search")).toHaveCount(0); // not needed for a handful
  await addPaused(page, [{ name: "Order 3" }]);
  await expect(page.getByLabel("Search")).toBeVisible();

  await page.getByLabel("Search").fill("order");
  await expect(page).toHaveURL("/watches?search=order");
  await expect(page.getByRole("listitem").filter({ hasText: "Paused" })).toHaveCount(3);
  await page.getByLabel("Tag").selectOption("Work");
  await expect(page).toHaveURL("/watches?search=order&tag=Work");
  await expect(page.getByRole("listitem").filter({ hasText: "Paused" })).toHaveCount(2);
  await page.getByRole("link", { name: "Order 2" }).click();
  await expect(page.getByRole("heading", { name: "Order 2", level: 1 })).toBeVisible();
  await page.goBack();
  await expect(page.getByLabel("Search")).toHaveValue("order");
  await expect(page.getByRole("listitem").filter({ hasText: "Paused" })).toHaveCount(2);

  await page.getByLabel("State").selectOption("active");
  await expect(page.getByText("No watch fits this.")).toBeVisible();
  await page.getByRole("link", { name: "Show all" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Paused" })).toHaveCount(6);
});

const box = (page: Page, name: string) => page.getByRole("checkbox", { name, exact: true });
const bar = (page: Page) => page.getByRole("region", { name: "Selected watches" });

test.describe("on a folded phone", () => {
  test.use({ viewport: SIZES["280"], hasTouch: true });

  test("select some, pause them, tag them, delete two", async ({ page }) => {
    for (const name of ["Order 1", "Order 2", "Order 3", "Passport"]) {
      const areas = [{ name: "A", selector: "h1" }];
      await page.request.post("/api/watches", { data: { url: "http://testsite:8000/", name, areas } });
    }
    await page.goto("/watches");
    await page.getByRole("button", { name: "Select" }).tap();
    for (const name of ["Order 1", "Order 2", "Order 3"]) await box(page, name).tap();
    await expect(bar(page)).toContainText("3 selected");
    await bar(page).getByRole("button", { name: "Pause" }).tap();
    await expect(page.getByRole("status").filter({ hasText: "Paused 3 watches." })).toBeVisible();
    await expect(item(page, "Order 2")).toContainText("Paused");
    await expect(item(page, "Passport")).not.toContainText("Paused");

    await bar(page).getByRole("button", { name: "All" }).tap();
    await bar(page).getByRole("button", { name: "Check" }).tap();
    await expect(page.getByText("Checking 1 watch. Order 1 is paused. Order 2 is paused. Order 3 is paused.")).toBeVisible();

    await box(page, "Passport").tap(); // and is no longer selected
    await bar(page).getByRole("button", { name: "Tag" }).tap();
    await page.getByRole("dialog").getByLabel("Tag").fill("Work");
    await page.getByRole("dialog").getByRole("button", { name: "Add" }).tap();
    await expect(page.getByText("Tagged 3 watches with “Work”.")).toBeVisible();
    const tags = async () => (await (await page.request.get("/api/watches")).json()).map((w: { tags: string[] }) => w.tags);
    expect(await tags()).toEqual([["Work"], ["Work"], ["Work"], []]);

    await box(page, "Order 3").tap();
    await bar(page).getByRole("button", { name: "Delete" }).tap();
    await expect(page.getByRole("dialog")).toContainText("Delete 2 watches and their history?");
    await page.getByRole("dialog").getByRole("button", { name: "Delete" }).tap();
    await expect(page.getByText("Deleted 2 watches.")).toBeVisible();
    await expect(bar(page)).toHaveCount(0);
    await expect(page.getByRole("main").getByRole("listitem")).toHaveCount(2);
  });
});

test("what leaves the list isn't selected any more", async ({ page }) => {
  await addPaused(page, ["Order 1", "Order 2", "Order 3", "Passport", "Rent", "School"].map((name) => ({ name })));
  await page.goto("/watches");
  await page.getByRole("button", { name: "Select" }).click();
  await bar(page).getByRole("button", { name: "All" }).click();
  await expect(bar(page)).toContainText("6 selected");
  await page.getByLabel("Search").fill("order");
  await expect(bar(page)).toContainText("3 selected");
  const [first] = await (await page.request.get("/api/watches")).json();
  await page.request.delete(`/api/watches/${first.id}`); // on another device
  await expect(bar(page)).toContainText("2 selected");
  await page.getByLabel("Search").fill("");
  await expect(page.getByRole("checkbox")).toHaveCount(5);
  await expect(bar(page)).toContainText("2 selected"); // the others didn't come back selected
});

test("selecting works by keyboard", async ({ page }) => {
  await addPaused(page, [{ name: "Order 1" }, { name: "Order 2" }]);
  await page.goto("/watches");
  const select = page.getByRole("button", { name: "Select" });
  await select.press("Enter");
  await box(page, "Order 1").press("Space");
  await expect(bar(page)).toContainText("1 selected");
  await bar(page).getByRole("button", { name: "Tag" }).press("Enter");
  await expect(page.getByRole("dialog").getByLabel("Tag")).toBeFocused();
  await page.keyboard.press("Escape"); // only the dialog
  await expect(bar(page).getByRole("button", { name: "Tag" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(bar(page)).toHaveCount(0);
  await expect(select).toBeFocused();
});

test("the bar fits everywhere, and covers nothing", async ({ page }) => {
  await addPaused(page, Array.from({ length: 12 }, (_, i) => ({ name: `Order ${i}` })));
  await page.goto("/watches");
  await page.getByRole("button", { name: "Select" }).click();
  await bar(page).getByRole("button", { name: "All" }).click();
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const size of Object.values(SIZES)) {
      await page.setViewportSize(size);
      await checkScreen(page, { largeText: true });
      await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
      const last = (await page.getByRole("main").getByRole("listitem").last().boundingBox())!;
      const top = (await bar(page).boundingBox())!.y;
      expect(last.y + last.height, `${size.width} px`).toBeLessThanOrEqual(top);
    }
  }
});

test("pause, resume, check now and duplicate", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const id = await addWatch(page, site);
  await page.goto(`/watches/${id}`);
  await expect(page.getByText(/^Checked at \d\d:\d\d\. Next check (tomorrow )?at \d\d:\d\d\.$/)).toBeVisible();
  await expect(page.getByText("Checks every hour.")).toBeVisible();

  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByText("This watch is paused.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Check now" })).toBeDisabled();
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByRole("button", { name: "Pause" })).toBeVisible();

  await site.shows(order("2 February"));
  await page.getByRole("button", { name: "Check now" }).click();
  await expect(page.getByRole("definition").filter({ hasText: "2 February" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("link", { name: /14 January → 2 February/ })).toBeVisible();

  await page.getByRole("button", { name: "Duplicate" }).click();
  await expect(page.getByRole("heading", { name: "Order 4821 (copy)", level: 1 })).toBeVisible();
});

test("deleting asks first, and Escape cancels", async ({ page }) => {
  await addPaused(page, [{ name: "Order 1" }]);
  await page.goto("/watches");
  await page.getByRole("link", { name: "Order 1" }).click();
  await page.getByRole("button", { name: "Delete" }).click();
  const dialog = page.getByRole("dialog", { name: "Delete “Order 1” and its history?" });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("button", { name: "Delete" })).toBeFocused();
  await page.getByRole("button", { name: "Delete" }).click();
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL("/watches");
  await expect(page.getByRole("heading", { name: "Nothing to watch yet" })).toBeVisible();
});

test("editing the schedule keeps the texts, and what was typed", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const id = await addWatch(page, site, { tags: ["Work"], active_from: "08:00", active_to: "18:00" });
  await page.goto(`/watches/${id}`);
  await page.getByRole("link", { name: "Edit" }).click();
  await page.getByText("More options").click();
  await expect(page.getByLabel("Tags")).toHaveValue("Work");
  await expect(page.getByLabel("From", { exact: true })).toHaveValue("08:00");
  await page.getByLabel("Check every").fill("30");
  await page.getByLabel("Unit").selectOption("minutes");
  await page.getByLabel("From", { exact: true }).fill("");
  await page.getByLabel("Until", { exact: true }).fill("");
  await check(page, id); // news arrives while typing, and must not undo it
  await page.waitForTimeout(1500);
  await expect(page.getByLabel("Check every")).toHaveValue("30");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page).toHaveURL(`/watches/${id}`);
  await expect(page.getByText("Checks every 30 minutes.")).toBeVisible();
  expect((await readWatch(page, id)).areas[0].text).toBe("14 January");
});

test("pick a missing area again", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const id = await addWatch(page, site);
  const { areas } = await readWatch(page, id);
  await site.shows(`<title>Order</title><section id="new"><h2>Delivery</h2><p>15 January</p></section>`);
  await check(page, id);
  await page.goto(`/watches/${id}`);
  await expect(page.getByText("Can't find “Delivery date”")).toBeVisible();
  await page.getByRole("link", { name: "Pick it again" }).click();
  await expect(page.getByText("Tap on “Delivery date” to pick it again.")).toBeVisible();
  await expect(page.getByRole("img", { name: "The page" })).toBeVisible({ timeout: 30_000 });
  await tapOn(page, "15 January");
  await page.getByRole("button", { name: "Watch this" }).click();
  await expect(page.getByRole("list", { name: "What you're watching" }).getByRole("listitem")).toHaveCount(1);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("definition").filter({ hasText: "15 January" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Can't find")).toHaveCount(0);
  expect((await readWatch(page, id)).areas[0].id).toBe(areas[0].id);
});

test("the list shows the area that changed", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const areas = [
    { name: "Date", selector: "#order p:nth-of-type(1) b" },
    { name: "Date of order", selector: "#order p:nth-of-type(2) b" },
  ];
  const id = await addWatch(page, site, { areas });
  await site.shows(order("14 January", "On hold"));
  await check(page, id);
  await page.goto("/watches");
  await expect(item(page, "Order 4821").locator("mark")).toHaveText("On hold");
  await expect(item(page, "Order 4821")).toContainText(", was Confirmed");

  // Both names start the same, and only the second one can't be found.
  await site.shows(`<title>Order</title><div id="order"><p>Date: <b>14 January</b></p></div>`);
  await check(page, id);
  await page.goto(`/watches/${id}`);
  await page.getByRole("link", { name: "Pick it again" }).click();
  await expect(page.getByText("Tap on “Date of order” to pick it again.")).toBeVisible();
});

test("says when a page is too long to compare completely", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(`<p>${"word ".repeat(50_000)}</p>`);
  const id = await addWatch(page, site, { areas: [{ name: "All", selector: null }] });
  await page.goto(`/watches/${id}`);
  await expect(page.getByText("Only the first 200,000 characters are compared.")).toBeVisible();
});

test("a watch that doesn't exist", async ({ page }) => {
  for (const id of ["nonsense", "00000000-0000-0000-0000-000000000000"]) {
    await page.goto(`/watches/${id}`);
    await expect(page.getByRole("heading", { name: "This page doesn't exist" })).toBeVisible();
  }
});

test("the browser can't reach the app's own services", async ({ page }) => {
  for (const url of ["http://api:8000/api/health", "http://frontend:3000/", "http://db:5432/", "http://caddy/"]) {
    const data = { url, areas: [{ name: "A", selector: null }], loading: "browser" };
    const { id } = await (await page.request.post("/api/watches", { data })).json();
    await expect.poll(async () => (await readWatch(page, id)).problem?.code, { timeout: 60_000 }).toBe("no_answer");
  }
});

test("the watches screens are right at every size", async ({ page }) => {
  test.setTimeout(180_000);
  const site = new WatchedPage();
  const long = "unbreakable".repeat(12);
  await site.shows(order(long));
  const id = await addWatch(page, site, { name: long.slice(0, 100), tags: [long.slice(0, 30)] });
  await site.shows(order(`${long}2`));
  await check(page, id);
  await site.shows("", { status: 503 });
  await check(page, id);
  await addPaused(page, ["B", "C", "D", "E", "F"].map((name) => ({ name })));

  const errors = watchForErrors(page);
  for (const path of ["/watches", `/watches/${id}`, `/watches/${id}/edit`]) {
    await page.goto(path);
    if (path.endsWith("edit")) await page.getByText("More options").click();
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      for (const viewport of Object.values(SIZES)) {
        await page.setViewportSize(viewport);
        await checkScreen(page);
      }
    }
  }
  await page.goto(`/watches/${id}`);
  await page.getByRole("button", { name: "Delete" }).click();
  await page.setViewportSize(SIZES["280"]);
  await expect(page.getByRole("dialog")).toBeInViewport({ ratio: 1 });
  expect(errors).toEqual([]);
});
