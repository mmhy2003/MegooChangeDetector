import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

import { checkScreen } from "./screens.ts";
import { addWatch, check, chooser, done, pick, signUp, WatchedPage } from "./testsite.ts";
import { SIZES } from "../sizes.ts";

const SITE = "http://testsite:8000";

test.setTimeout(150_000);
test.beforeEach(({ page }) => signUp(page));

type Step = { answer?: object; picks?: { contains: string; name: string; may_disappear?: boolean }[]; status?: number; delay?: number };

const judged = (matters: string, summary = "", highlight = "", reason = "Because of the test") => ({ answer: { reason, matters, summary, highlight } });

/** A pretend model, which passes the app's trial first. */
class Model {
  readonly key = `sk-SECRET-${randomUUID()}`;

  async does(...steps: Step[]) {
    const response = await fetch(`${SITE}/control/ai`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: this.key, steps }),
    });
    expect(response.status).toBe(204);
  }

  async asked(): Promise<string[]> {
    return (await (await fetch(`${SITE}/control/ai/${this.key}`)).json()).map((question: object) => JSON.stringify(question));
  }

  static async add(page: Page): Promise<Model> {
    const model = new Model();
    await model.does();
    const data = { provider: "other", model: "pretender", name: "Pretender", address: `${SITE}/ai/v1`, key: model.key, understood: true };
    expect((await page.request.post("/api/ai/models", { data })).status()).toBe(201);
    await expect.poll(async () => (await (await page.request.get("/api/ai/models")).json())[0].state, { timeout: 60_000 }).toBe("ready");
    return model;
  }
}

const shop = (price: string, more = "") => `<title>Trail shoe</title><body style="margin:0;font:20px sans-serif">
  <nav><a href="#">Home</a></nav><main><h1>Trail shoe</h1><p id="price">${price}</p><div id="slots">${more}</div><p>Free delivery</p></main>`;

const areas = (page: Page) => page.getByRole("list", { name: "What you're watching" }).getByRole("listitem");
const PRICE = { name: "Price", selector: "#price" };

async function describe(page: Page, site: WatchedPage, wish: string) {
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill(site.url);
  await page.getByLabel("What matters to you").fill(wish);
  await page.getByRole("button", { name: "Load page" }).click();
}

async function everySize(page: Page) {
  for (const size of Object.values(SIZES)) {
    await page.setViewportSize(size);
    await checkScreen(page);
  }
  await page.emulateMedia({ colorScheme: "dark" });
  await checkScreen(page);
  await page.emulateMedia({ colorScheme: "light" });
  await page.setViewportSize(SIZES["390"]);
}

test("describing it in words finds the area and starts a watch", async ({ page }) => {
  const [site, ai] = [new WatchedPage(), await Model.add(page)];
  await site.shows(shop("$620"));
  await ai.does({ picks: [{ contains: "$620", name: "Price" }], delay: 1 });
  await describe(page, site, "the price falls below 500");
  await expect(page.getByText("Looking for it on the page…")).toBeVisible({ timeout: 40_000 });
  await expect(page.getByRole("heading", { name: "Found on the page" })).toBeVisible({ timeout: 40_000 });
  await expect(areas(page)).toHaveCount(1);
  await expect(areas(page).getByLabel("Name")).toHaveValue("Price");
  await expect(areas(page)).toContainText("$620");
  await expect(chooser(page)).toHaveCount(0);
  await everySize(page);
  await page.getByRole("button", { name: "Choose myself" }).click();
  await pick(page, "Free delivery");
  await done(page);
  await expect(areas(page)).toHaveCount(2);
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  await expect(page.getByText("What matters to you: the price falls below 500")).toBeVisible();
});

test("something that isn't there yet shows as empty, and alerts when it appears", async ({ page }) => {
  const [site, ai] = [new WatchedPage(), await Model.add(page)];
  await site.shows(shop("$620"));
  await ai.does({ picks: [{ contains: "slots", name: "Appointments" }] });
  await describe(page, site, "a slot opens");
  await expect(areas(page)).toContainText("Empty now", { timeout: 60_000 });
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  await expect(page.getByText("Empty now")).toBeVisible({ timeout: 40_000 });
  const id = page.url().split("/").at(-1)!;
  await site.shows(shop("$620", "3 March, 10:20"));
  await ai.does(judged("yes", "A slot opened on 3 March, 10:20", "3 March, 10:20"));
  await check(page, id);
  await page.goto("/");
  await expect(page.getByRole("link", { name: /A slot opened on/ }).locator("mark")).toHaveText("3 March, 10:20", { timeout: 30_000 });
});

test("AI finds nothing, or fails, and picking by hand still works", async ({ page }) => {
  const [site, ai] = [new WatchedPage(), await Model.add(page)];
  await site.shows(shop("$620"));
  await ai.does({ picks: [] });
  await describe(page, site, "the dollar falls");
  await expect(page.getByText("AI didn't find that on the page. Pick it yourself.")).toBeVisible({ timeout: 60_000 });
  await pick(page, "$620");
  await done(page);
  await expect(areas(page)).toHaveCount(1);
  await ai.does({ status: 401 });
  await page.getByRole("button", { name: "Find it" }).click();
  await expect(page.getByText("testsite:8000 doesn't accept the key. Enter it again. Pick it yourself.")).toBeVisible({ timeout: 40_000 });
  await done(page);
  await expect(areas(page)).toHaveCount(1); // what was picked stays
  await everySize(page);
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
});

test("a change that doesn't matter is on the ignored list, and can be corrected", async ({ page }) => {
  const [site, ai] = [new WatchedPage(), await Model.add(page)];
  await site.shows(shop("$620"));
  const id = await addWatch(page, site, { name: "Shoes", areas: [PRICE], wish: "the price falls below 500" });
  await ai.does(judged("no", "Price fell from $620 to $590", "$590", "590 is still above 500"));
  await site.shows(shop("$590"));
  await check(page, id);
  await page.goto("/");
  await page.getByRole("link", { name: "1 change ignored this week" }).click({ timeout: 30_000 });
  await expect(page.getByRole("heading", { name: "Ignored changes" })).toBeVisible();
  await expect(page.getByText("590 is still above 500")).toBeVisible();
  await everySize(page);
  await page.getByRole("link", { name: /Price fell from/ }).click();
  await expect(page.getByText("You asked to hear when: the price falls below 500")).toBeVisible();
  await expect(page.getByText("AI ignored it: 590 is still above 500")).toBeVisible();
  await everySize(page);
  await page.getByRole("button", { name: "Should have told me" }).click();
  await expect(page.getByText("AI will remember that.")).toBeVisible();
  await page.goto("/");
  await expect(page.getByRole("link", { name: /Price fell from/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /ignored this week/ })).toHaveCount(0);

  await ai.does(judged("yes", "Price fell from $590 to $480", "$480"));
  await site.shows(shop("$480"));
  await check(page, id);
  await page.getByRole("link", { name: /Price fell from \$590 to \$480/ }).click({ timeout: 30_000 });
  expect((await ai.asked()).at(-1)).toContain("They said they should have been told");
  await page.getByRole("button", { name: "Not useful" }).click();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByRole("button", { name: "Not useful" })).toBeVisible();
});

test("a wish and a summary in Arabic", async ({ page }) => {
  const [site, ai] = [new WatchedPage(), await Model.add(page)];
  await site.shows(shop("٦٢٠"));
  const id = await addWatch(page, site, { name: "Shoes", areas: [PRICE], wish: "عندما ينخفض السعر" });
  await ai.does(judged("yes", "انخفض السعر من ٦٢٠ إلى ٤٨٠", "٤٨٠", "انخفض السعر"));
  await site.shows(shop("٤٨٠"));
  await check(page, id);
  await page.goto("/");
  await page.getByRole("link", { name: /انخفض السعر/ }).click({ timeout: 30_000 });
  await expect(page.getByRole("heading", { level: 1 }).locator("mark")).toHaveText("٤٨٠");
  await everySize(page);
});

test("a hosted model explains first, a local one doesn't", async ({ page }) => {
  await page.goto("/settings/ai");
  const ai = page.getByRole("region", { name: "AI" });
  await ai.getByRole("button", { name: "Add a model" }).click();
  await ai.getByLabel("Model", { exact: true }).fill("gpt-of-the-day");
  await ai.getByLabel("Key", { exact: true }).fill("sk-SECRET-never-sent");
  await everySize(page);
  await ai.getByRole("button", { name: "Add", exact: true }).click();
  await expect(ai.getByText(/will be sent to OpenAI, also of pages behind a login/)).toBeVisible();
  await ai.getByLabel("Provider").selectOption("ollama");
  await ai.getByLabel("Address").fill(`${SITE}/ollama`);
  await ai.getByRole("button", { name: "Add", exact: true }).click();
  const model = ai.getByRole("listitem", { name: "gpt-of-the-day" });
  await expect(model).toContainText("Ollama doesn't have the model “gpt-of-the-day”. It has: qwen3.5:4b, gemma4:e4b.", { timeout: 60_000 });
  const local = new Model();
  await local.does();
  await model.getByRole("button", { name: "Edit" }).click();
  await ai.getByLabel("Model", { exact: true }).fill(local.key);
  await ai.getByLabel("Name", { exact: true }).fill("Small one");
  await ai.getByRole("button", { name: "Save" }).click();
  await expect(ai.getByRole("listitem", { name: "Small one" })).toContainText("Works.", { timeout: 60_000 });
  await everySize(page);
  await ai.getByRole("button", { name: "Delete" }).click();
  await expect(ai.getByRole("listitem")).toHaveCount(0);
});

test("a refused key shows on the home screen, and changes still alert", async ({ page }) => {
  const [site, ai] = [new WatchedPage(), await Model.add(page)];
  await site.shows(shop("$620"));
  const id = await addWatch(page, site, { name: "Shoes", areas: [PRICE], wish: "the price falls below 500" });
  await ai.does({ status: 401 });
  await site.shows(shop("$590"));
  await check(page, id);
  await page.goto("/");
  await expect(page.getByText("AI isn't working")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/doesn't accept the key. Enter it again. Until then, you hear about every change./)).toBeVisible();
  await everySize(page);
  await page.getByRole("link", { name: /Price: \$620/ }).click();
  await expect(page.getByText("AI couldn't look at this one, so you were told.")).toBeVisible();

  await page.goto("/");
  await page.getByRole("link", { name: "See the settings" }).click();
  await expect(page).toHaveURL("/settings/ai");
  await page.getByRole("link", { name: "Back" }).click();
  const entry = page.getByRole("navigation", { name: "Settings" }).getByRole("link", { name: /^AI/ });
  await expect(entry).toContainText("Needs you");
  await everySize(page);
  await ai.does(); // the key works again
  await entry.click();
  await page.getByRole("button", { name: "Try it" }).click();
  await expect(page.getByRole("listitem", { name: "Pretender" })).toContainText("Works.", { timeout: 60_000 });
  await page.getByRole("link", { name: "Back" }).click();
  await expect(entry).toBeVisible();
  await expect(entry).not.toContainText("Needs you");
});

test("find it again after the page has changed", async ({ page }) => {
  const [site, ai] = [new WatchedPage(), await Model.add(page)];
  await site.shows(shop("$620"));
  const id = await addWatch(page, site, { name: "Shoes", areas: [PRICE], wish: "the price falls below 500" });
  await site.shows(shop("$610").replace('id="price"', 'id="cost"'));
  await check(page, id);
  await page.goto(`/watches/${id}`);
  await expect(page.getByRole("link", { name: "Pick it myself" })).toBeVisible();
  await everySize(page);
  await ai.does({ picks: [{ contains: "$610", name: "Cost" }] });
  await page.getByRole("link", { name: "Find it again" }).click();
  await expect(areas(page)).toContainText("$610", { timeout: 60_000 });
  await expect(areas(page).getByLabel("Name")).toHaveValue("Price"); // the user's name for it
  expect((await ai.asked()).at(-1)).toContain("Price: $620");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("$610")).toBeVisible({ timeout: 40_000 });
});

test("without a model, everything is as before", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(shop("$620"));
  await page.goto("/watches/new");
  await expect(page.getByLabel("What matters to you")).toHaveCount(0);
  await expect(page.getByText("Want to describe in words what matters?")).toBeVisible();
  await checkScreen(page);
  await page.getByLabel("Page", { exact: true }).fill(site.url);
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(page.getByRole("img", { name: "The page" })).toBeVisible({ timeout: 40_000 });
  const id = await addWatch(page, site, { name: "Shoes", areas: [PRICE] });
  await site.shows(shop("$480"));
  await check(page, id);
  await page.goto("/");
  await page.getByRole("link", { name: /Price: \$620/ }).click({ timeout: 30_000 });
  await expect(page.getByRole("region", { name: "AI" })).toHaveCount(0);
});

test("AI is never told addresses, selectors or keys", async ({ page }) => {
  const [site, ai] = [new WatchedPage(), await Model.add(page)];
  await site.shows(shop("$620"));
  const id = await addWatch(page, site, { name: "Shoes", areas: [PRICE], wish: "it gets cheaper" });
  await ai.does(judged("yes"));
  await site.shows(shop("$590"));
  await check(page, id);
  await expect.poll(async () => (await ai.asked()).length, { timeout: 30_000 }).toBe(3); // two for the trial
  for (const question of await ai.asked()) for (const secret of [site.name, "#price", "testsite", "sk-SECRET"]) expect(question).not.toContain(secret);
});
