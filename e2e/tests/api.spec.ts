import { expect, test, type Page } from "@playwright/test";

import { check, readWatch, signUp, WatchedApi, WatchedPage } from "./testsite.ts";

test.setTimeout(90_000);
test.beforeEach(({ page }) => signUp(page));

const KEY = "sk-SECRET-0123456789";
const order = (id: number, state: string, more = {}) => ({ id, state, ...more });
const shop = (...orders: object[]) => ({ total: 1249.5, in_stock: false, orders });

const tree = (page: Page) => page.getByRole("dialog", { name: "Choose values" });
const row = (page: Page, name: string | RegExp) => page.getByRole("treeitem", { name });
const chosen = (page: Page, name: string) => page.getByRole("list", { name: "What you're watching" }).getByRole("listitem").filter({ has: page.locator(`input[value="${name}"]`) });

/** On the screen for a new watch, up to choosing. */
async function fetchFrom(page: Page, url: string) {
  await page.goto("/watches/new");
  await page.getByRole("radio", { name: "API" }).check();
  await page.getByLabel("Address", { exact: true }).fill(url);
  await page.getByRole("button", { name: "Fetch" }).click();
}

const done = async (page: Page) => {
  await tree(page).getByRole("button", { name: "Done" }).click();
  await expect(tree(page)).toHaveCount(0);
};

/** Saves the watch, and waits for its first check. */
async function startWatching(page: Page): Promise<string> {
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  const id = page.url().split("/").pop()!;
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 30_000 }).not.toBeNull();
  return id;
}

const changes = async (page: Page, id: string): Promise<string[]> => (await (await page.request.get(`/api/changes?watch=${id}`)).json()).changes.map((change: { description: string }) => change.description);

async function addHeader(page: Page, name: string, value: string) {
  const headers = page.getByRole("group", { name: "Headers" });
  if (!(await headers.isVisible())) await page.getByText("Request options").click();
  await headers.getByRole("button", { name: "Add header" }).click();
  await headers.getByLabel("Name").last().fill(name);
  await headers.getByRole("textbox", { name: `Value of ${name}` }).fill(value);
}

test("from an address to a change", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: shop(order(4821, "new"), order(4820, "sent")) });
  await fetchFrom(page, api.url);
  await row(page, "total, 1249.5").click();
  await row(page, "state, new").click();
  await expect(tree(page).getByText("2 chosen")).toBeVisible();
  await done(page);
  await expect(chosen(page, "total").getByLabel("Tell me when").locator("option")).toHaveText(["the number changes", "it falls below", "it rises above", "it disappears or comes back"]);
  await chosen(page, "total").getByLabel("Tell me when").selectOption("it falls below");
  await chosen(page, "total").getByLabel("Number").fill("1000");
  await expect(chosen(page, "orders 4821, state").getByRole("radio", { name: "The one with id 4821, wherever it is" })).toBeChecked();
  const id = await startWatching(page);
  await expect(page.getByText("Fetched directly, without the browser.")).toBeVisible();
  await expect(page.getByText("Tells you when it falls below 1000")).toBeVisible();

  // A new entry at the top is no change of this one.
  await api.answers({ json: shop(order(4822, "new"), order(4821, "new")) });
  await check(page, id);
  expect(await changes(page, id)).toEqual([]);
  await api.answers({ json: { ...shop(order(4822, "new"), order(4821, "shipped")), total: 999.9 } });
  await check(page, id);
  expect(await changes(page, id)).toEqual(["total: 1249.5 → 999.9, below 1000 and 1 more"]);
  await page.getByRole("link", { name: /below 1000/ }).click();
  await expect(page.getByText("orders 4821, state")).toBeVisible();
  await expect(page.getByText("shipped")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open address" })).toHaveAttribute("href", api.url);
  await expect(page.getByText("There are no pictures of this change.")).toHaveCount(0);
});

test("an entry by its place", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: shop(order(1, "new"), order(2, "sent")) });
  await fetchFrom(page, api.url);
  await row(page, "state, new").click();
  await done(page);
  await chosen(page, "orders 1, state").getByRole("radio", { name: "Always the first one" }).check();
  const id = await startWatching(page);
  await api.answers({ json: shop(order(3, "paid"), order(1, "new")) });
  await check(page, id);
  expect(await changes(page, id)).toEqual(["orders 1, state: new → paid"]);
});

test("new entries of a list", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: shop(order(1, "new")) });
  await fetchFrom(page, api.url);
  await row(page, "orders, list of 1").locator("[data-tick]").click();
  await done(page);
  await expect(chosen(page, "orders").getByLabel("Tell me when")).toHaveValue("added");
  await expect(chosen(page, "orders").getByRole("radio", { name: "its id is new" })).toBeChecked();
  const id = await startWatching(page);
  await api.answers({ json: shop(order(2, "new"), order(1, "sent")) });
  await check(page, id);
  expect(await changes(page, id)).toEqual(["New in orders: “id: 2, state: new”"]);
});

test("new entries of a list that is empty at first", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: shop() });
  await fetchFrom(page, api.url);
  await row(page, "orders, Empty list").click();
  await done(page);
  const id = await startWatching(page);
  await api.answers({ json: shop(order(1, "new")) });
  await check(page, id);
  await api.answers({ json: shop(order(1, "sent")) });
  await check(page, id);
  expect(await changes(page, id)).toEqual(["New in orders: “id: 1, state: new”"]);
});

test("something becomes true", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: shop() });
  await fetchFrom(page, api.url);
  await row(page, "in_stock, false").press(" ");
  await done(page);
  await chosen(page, "in_stock").getByLabel("Tell me when").selectOption("it becomes true");
  const id = await startWatching(page);
  await expect(page.getByText("Tells you when it becomes true")).toBeVisible();
  await api.answers({ json: { ...shop(), in_stock: true } });
  await check(page, id);
  expect(await changes(page, id)).toEqual(["in_stock is true now"]);
});

test("with a key and POST", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: { message: `Who are you? Not ${KEY}` }, status: 401 }, { json: shop() });
  await page.goto("/watches/new");
  await page.getByRole("radio", { name: "API" }).check();
  await page.getByLabel("Address", { exact: true }).fill(api.url);
  await addHeader(page, "X-Key", KEY);
  await expect(page.getByText("This connection isn't encrypted.")).toBeVisible();
  await page.getByText("Request options").click(); // closes it
  await page.getByRole("button", { name: "Fetch" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "The API refuses the request (401). Check the key in the request options." })).toBeVisible();
  await expect(page.getByLabel("What the API said")).toHaveText('{"message":"Who are you? Not ••••••••"}');
  await expect(page.getByRole("group", { name: "Headers" })).toBeVisible(); // it has opened by itself
  await page.getByLabel("Method").selectOption("POST");
  await page.getByLabel("Text to send").fill('{"page": 1}');
  await page.getByRole("button", { name: "Fetch" }).click();
  await row(page, "total, 1249.5").click();
  await done(page);
  const id = await startWatching(page);
  await expect(page.getByText("Asks with POST.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open address" })).toHaveCount(0);
  const last = (await api.asked()).at(-1)!;
  expect([last.method, last.body, last.headers["x-key"], last.headers["user-agent"]]).toEqual(["POST", '{"page": 1}', KEY, "Change Detector"]);

  // The key isn't shown again, and stays when something else is changed.
  await page.getByRole("link", { name: "Edit" }).click();
  await page.getByText("Request options").click();
  await expect(page.getByRole("group", { name: "Headers" }).getByText("Saved")).toBeVisible();
  expect(await page.content()).not.toContain(KEY);
  await page.getByText("More options").click();
  await page.getByLabel("Check every").fill("3");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Checks every 3 hours.")).toBeVisible();
  const saved = await readWatch(page, id);
  expect(saved.areas[0].text).toBe("1249.5"); // it hasn't started over
  await check(page, id);
  expect((await api.asked()).at(-1)!.headers["x-key"]).toBe(KEY);

  // Another site doesn't get it.
  await page.goto(`/watches/${id}/edit`);
  await page.getByLabel("Address", { exact: true }).fill(api.url.replace("testsite", "other.testsite"));
  await expect(page.getByText("This is another site")).toBeVisible();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "They belonged to another site." })).toBeVisible();
});

test("a key in the address is hidden", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: shop() });
  await page.goto("/watches/new");
  await page.getByRole("radio", { name: "API" }).check();
  await page.getByLabel("Address", { exact: true }).fill(`${api.url}?page=2&api_key=${KEY}`);
  await page.getByRole("button", { name: "Move api_key to the hidden values" }).click();
  await expect(page.getByLabel("Address", { exact: true })).toHaveValue(`${api.url}?page=2`);
  await expect(page.getByRole("group", { name: "Address parameters" }).getByRole("textbox", { name: "Value of api_key" })).toHaveValue(KEY);
  await page.getByRole("button", { name: "Fetch" }).click();
  await row(page, "total, 1249.5").click();
  await done(page);
  const id = await startWatching(page);
  expect((await api.asked()).at(-1)!.query).toEqual([["page", "2"], ["api_key", KEY]]);
  expect(await (await page.request.get(`/api/watches/${id}`)).text()).not.toContain(KEY);
});

test("the switch keeps the address, also by keyboard", async ({ page }) => {
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill("api.example.com/x");
  await page.getByRole("radio", { name: "Web page" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "API" })).toBeChecked();
  await expect(page.getByLabel("Address", { exact: true })).toHaveValue("api.example.com/x");
  await expect(page.getByRole("combobox", { name: "Login" })).toHaveCount(0);
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByLabel("Page", { exact: true })).toHaveValue("api.example.com/x");
});

test("a page that is an API, and an API that is a page", async ({ page }) => {
  const [api, site] = [new WatchedApi(), new WatchedPage()];
  await api.answers({ json: shop() });
  await site.shows("<title>Shop</title><h1>Hello</h1>");
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill(api.url);
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(page.getByText("This address gives data, not a page.")).toBeVisible({ timeout: 40_000 });
  await page.getByRole("button", { name: "Switch to API" }).click();
  await expect(row(page, "total, 1249.5")).toBeVisible();
  await done(page);
  await page.getByLabel("Address", { exact: true }).fill(site.url);
  await page.getByRole("button", { name: "Fetch" }).click();
  await expect(page.getByText("This is a web page.")).toBeVisible();
  await page.getByRole("button", { name: "Switch to Web page" }).click();
  await expect(page.getByRole("dialog", { name: "Choose what to watch" })).toBeVisible({ timeout: 40_000 });
});

test("a value that is gone is chosen again", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: { shop: { total: 5 } } });
  await fetchFrom(page, api.url);
  await row(page, "shop, 1 value").press("ArrowRight");
  await row(page, "total, 5").click();
  await done(page);
  const id = await startWatching(page);
  await api.answers({ json: { shop: {}, store: { total: 6 } } });
  await check(page, id);
  await page.goto(`/watches/${id}`);
  await expect(page.getByText("Can't find “total”")).toBeVisible();
  await page.getByRole("link", { name: "Choose it again" }).click();
  const dialog = page.getByRole("dialog", { name: "Choose “total” again" });
  await dialog.getByRole("searchbox").fill("total");
  await row(page, "total, 6, in store").click();
  await expect(dialog).toHaveCount(0);
  await expect(chosen(page, "total")).toContainText("Now: 6");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Can't find")).toHaveCount(0);
  await expect.poll(async () => (await readWatch(page, id)).areas[0].text, { timeout: 30_000 }).toBe("6");
  expect((await readWatch(page, id)).problem).toBeNull();
});

test("an answer that looks different asks to choose again", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: shop() });
  await fetchFrom(page, api.url);
  await row(page, /^Everything/).locator("[data-tick]").click();
  await done(page);
  const id = await startWatching(page);
  await api.answers({ json: { message: "We've moved" } });
  await check(page, id);
  expect(await changes(page, id)).toEqual([]);
  await page.goto(`/watches/${id}`);
  await expect(page.getByText("The answer looks completely different")).toBeVisible();
  await page.getByRole("link", { name: "Choose it again" }).click();
  await row(page, "message, We've moved").click();
  await done(page);
  await chosen(page, "Everything").getByRole("button", { name: "Remove Everything" }).click();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page).toHaveURL(`/watches/${id}`);
  await expect.poll(async () => (await readWatch(page, id)).areas[0].text, { timeout: 30_000 }).toBe("We've moved");
  await check(page, id);
  expect((await readWatch(page, id)).problem).toBeNull();
});

test("with other watches: cards, search, pause, duplicate", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: shop() });
  await fetchFrom(page, api.url);
  await row(page, "total, 1249.5").click();
  await done(page);
  await page.getByText("More options").click();
  await page.getByLabel("Name of the watch").fill("Shop API");
  await startWatching(page);
  await expect(page.getByRole("link", { name: "Open address" })).toHaveAttribute("href", api.url);
  await page.getByRole("button", { name: "Duplicate" }).click();
  await expect(page.getByRole("heading", { name: "Shop API (copy)" })).toBeVisible();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByText("This watch is paused.")).toBeVisible();
  await page.goto("/watches");
  const card = page.getByRole("listitem").filter({ hasText: "Shop API" });
  await expect(card).toHaveCount(2);
  await expect(card.first()).toContainText("1249.5");
  await expect(card.first()).toContainText(/Checked at \d\d:\d\d/);
});

test("a long list on a phone", async ({ page }) => {
  const api = new WatchedApi();
  await api.answers({ json: Array.from({ length: 5000 }, (_, i) => ({ id: i, name: `Something ${i}`, price: i / 100, tags: ["a", "b"] })) });
  await fetchFrom(page, api.url);
  await expect(row(page, "Show 50 more of 4950")).toBeVisible({ timeout: 15_000 });
  const begin = Date.now();
  await tree(page).getByRole("searchbox").fill("something 4999");
  await expect(row(page, "name, Something 4999, in 5000")).toBeVisible();
  expect(Date.now() - begin).toBeLessThan(2000);
  await tree(page).getByRole("searchbox").fill("");
  await expect(row(page, /^Everything/)).toBeVisible();
  expect(Date.now() - begin).toBeLessThan(4000);
});
