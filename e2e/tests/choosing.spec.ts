import { expect, test, type Page } from "@playwright/test";

import { checkScreen, restyle, watchForErrors } from "./screens.ts";
import { check, chooser, done, openChooser, parts, pick, readWatch, signUp, tapOn, WatchedPage } from "./testsite.ts";
import { ALL_SIZES, SIZES } from "../sizes.ts";

test.beforeEach(({ page }) => signUp(page));
test.setTimeout(120_000);

const shop = (price = "€50.00", more = "") => `<title>Trail shoe</title><body style="margin:0;font:20px sans-serif">
  <nav><a href="#">Home</a> <a href="#">Offers</a></nav><main><h1>Trail shoe</h1>
  <img src="/picture/shoe?sig=${price.length}" width="300" height="300" alt="A red shoe"><p>Price: <b id="price">${price}</b></p>
  <p id="old">€1.299</p><ul id="colours"><li>Red</li><li>Green</li></ul>
  <div id="slots" style="height:90px">${more}</div><p>Free delivery</p></main>`;

const choices = (page: Page) => chooser(page).getByRole("group", { name: "Tell me when" }).getByRole("radio").evaluateAll((radios) => radios.map((radio) => radio.closest("label")!.textContent));
const chosen = (page: Page) => chooser(page).getByRole("list", { name: "Already chosen" }).getByRole("listitem");

async function open(page: Page, html = shop()): Promise<WatchedPage> {
  const site = new WatchedPage();
  await site.shows(html);
  await openChooser(page, site.url);
  return site;
}

async function start(page: Page): Promise<string> {
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  return page.url().split("/").at(-1)!;
}

test.describe("on a folded phone", () => {
  test.use({ viewport: SIZES["280"], hasTouch: true, isMobile: true });

  test("a price below 45, by touch", async ({ page }) => {
    const site = await open(page);
    await tapOn(page, "€50.00");
    await expect(chooser(page).getByText("Read as 50.00")).toBeVisible();
    await chooser(page).getByLabel("it falls below").tap();
    await chooser(page).getByLabel("Number", { exact: true }).fill("55");
    await expect(chooser(page).getByText("That's the case already.")).toBeVisible();
    await chooser(page).getByLabel("Number", { exact: true }).fill("45");
    await expect(chooser(page).getByText("That's the case already.")).toHaveCount(0);
    await chooser(page).getByRole("button", { name: "Add", exact: true }).tap();
    await expect(chosen(page)).toContainText("it falls below 45");
    await done(page);
    const id = await start(page);
    await expect(page.getByText("Tells you when it falls below 45")).toBeVisible();
    await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 40_000 }).not.toBeNull();
    await site.shows(shop("€44.00"));
    await check(page, id);
    await page.goto("/");
    await expect(page.getByRole("link", { name: /Price: €50.00 → €44.00, below 45/ })).toBeVisible();
  });
});

test("a price below 45, with only the keyboard", async ({ page }) => {
  const site = new WatchedPage();
  await site.shows(shop());
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).focus();
  await page.keyboard.type(site.url);
  await page.keyboard.press("Enter");
  await expect(chooser(page)).toBeVisible({ timeout: 40_000 });
  const tabTo = async (name: RegExp | string, role: "button" | "searchbox" | "radio" | "spinbutton") => {
    const wanted = page.getByRole(role, { name });
    for (let i = 0; i < 40; i++) {
      if (await wanted.first().evaluate((e) => e === document.activeElement).catch(() => false)) return;
      await page.keyboard.press("Tab");
    }
    throw new Error(`Tab doesn't reach ${name}`);
  };
  await tabTo("Find on the page", "searchbox");
  await page.keyboard.type("50");
  await tabTo("€50.00", "button");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("radio", { name: "the number changes" })).toBeFocused(); // on with the choice
  await page.keyboard.press("ArrowDown");
  await tabTo("Number", "spinbutton");
  await page.keyboard.type("45");
  await tabTo("Add", "button");
  await page.keyboard.press("Enter");
  await expect(chosen(page)).toContainText("it falls below 45");
  await page.keyboard.press("Escape");
  await expect(chooser(page)).toHaveCount(0);
  await expect(page.locator(":focus")).toBeVisible(); // not lost
  await tabTo("Start watching", "button");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
});

test("each part offers what fits", async ({ page }) => {
  await open(page);
  const text = ["the text changes", "it contains", "it no longer contains", "it disappears or comes back"];
  const list = ["something new is added", "anything in it changes", "a word appears in it", "a picture appears in it"];
  await expect(chooser(page).getByText("Tap on what you want to watch.")).toBeVisible();
  await tapOn(page, "Free delivery");
  expect(await choices(page)).toEqual(text);
  await tapOn(page, "€50.00");
  expect(await choices(page)).toEqual(["the number changes", "it falls below", "it rises above", "it disappears or comes back"]);
  await tapOn(page, "A red shoe");
  await expect(chooser(page).getByText("Selected: A red shoe")).toBeVisible();
  expect(await choices(page)).toEqual(["it's a different picture", "it looks different", "it disappears or comes back"]);
  await tapOn(page, "Red");
  await chooser(page).getByRole("button", { name: "Larger" }).click();
  await expect(chooser(page).getByText("Selected: Red Green")).toBeVisible();
  expect(await choices(page)).toEqual(list);
  await tapOn(page, "slots");
  expect(await choices(page)).toEqual(["something appears in it"]);
  await chooser(page).getByRole("button", { name: "Whole page" }).click();
  expect(await choices(page)).toEqual(list);
  await expect(chooser(page).getByRole("radio", { name: "something new is added" })).toBeChecked();
});

test("a number that can be read in two ways", async ({ page }) => {
  await open(page);
  await tapOn(page, "€1.299");
  await expect(chooser(page).getByText("Read as 1,299")).toBeVisible();
  await chooser(page).getByRole("button", { name: "It's 1.299" }).click();
  await expect(chooser(page).getByText("Read as 1.299")).toBeVisible();
  await chooser(page).getByLabel("it rises above").click();
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click();
  await expect(chooser(page).getByRole("alert")).toHaveText("Say which number.");
  await expect(chooser(page).getByLabel("Number", { exact: true })).toBeFocused();
  await chooser(page).getByLabel("Number", { exact: true }).fill("2");
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click();
  await done(page);
  const id = await start(page);
  expect((await readWatch(page, id)).areas[0]).toMatchObject({ rule: "above", wanted: "2", point: "." });
});

test("nothing on the form is lost by opening and closing", async ({ page }) => {
  await open(page);
  await pick(page, "€50.00");
  await done(page);
  await page.getByText("More options").click();
  await page.getByLabel("Tags").fill("Work");
  await parts(page).getByLabel("Name").fill("What it costs");
  const button = page.getByRole("button", { name: "Choose parts" });
  await expect(page.locator("[data-unsaved]")).toHaveCount(1);
  for (const close of [() => done(page), () => page.keyboard.press("Escape"), () => page.goBack()]) {
    await button.click();
    await expect(chooser(page)).toBeVisible();
    await close();
    await expect(chooser(page)).toHaveCount(0);
    await expect(button).toBeFocused();
    await expect(page).toHaveURL(/\/watches\/new$/);
    await expect(page.getByLabel("Tags")).toHaveValue("Work");
    await expect(parts(page).getByLabel("Name")).toHaveValue("What it costs");
  }
  await page.goBack(); // and now really
  await expect(page).not.toHaveURL(/\/watches\/new$/);
});

test("the same part for two things, changed and removed", async ({ page }) => {
  await open(page);
  await pick(page, "€50.00");
  await tapOn(page, "€50.00");
  await expect(chooser(page).getByRole("button", { name: "Already watching" })).toBeDisabled();
  await chooser(page).getByLabel("it falls below").click();
  await chooser(page).getByLabel("Number", { exact: true }).fill("45");
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click();
  await expect(chosen(page)).toHaveCount(2);
  await expect(chooser(page).getByRole("heading", { name: "Watching 2" })).toBeVisible();

  await chosen(page).nth(1).getByRole("button", { name: /^Change/ }).click();
  await expect(chooser(page).getByRole("radio", { name: "it falls below" })).toBeChecked();
  await expect(chooser(page).getByRole("radio", { name: "it falls below" })).toBeFocused();
  await expect(chooser(page).getByRole("button", { name: "Larger" })).toHaveCount(0); // it stays this part
  await chooser(page).getByLabel("Number", { exact: true }).fill("40");
  await page.keyboard.press("Enter");
  await expect(chosen(page).nth(1)).toContainText("it falls below 40");
  await expect(chooser(page).getByRole("status").filter({ hasText: "Changed “Price”." })).toBeVisible();
  await chosen(page).nth(0).getByRole("button", { name: /^Remove/ }).click();
  await expect(chosen(page)).toHaveCount(1);
  await expect(chooser(page).getByRole("status").filter({ hasText: "Removed “Price”." })).toBeVisible();
  await expect(chooser(page).locator(":focus")).toBeVisible(); // not lost
  await done(page);
  // It can be changed on the form as well.
  await parts(page).getByLabel("Tell me when").selectOption("it rises above");
  await parts(page).getByLabel("Number", { exact: true }).fill("60");
  const id = await start(page);
  expect((await readWatch(page, id)).areas).toMatchObject([{ rule: "above", wanted: "60", point: "." }]);
});

test("waiting for a word to go away also allows the part to disappear", async ({ page }) => {
  await open(page);
  await tapOn(page, "Free delivery");
  await chooser(page).getByLabel("it no longer contains").click();
  await chooser(page).getByLabel("Word", { exact: true }).fill("Free");
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click();
  await done(page);
  await expect(parts(page).getByLabel("May disappear")).toBeChecked();
  await parts(page).getByLabel("May disappear").uncheck();
  await page.getByText("More options").click();
  await expect(page.getByLabel("How to load the page")).toBeVisible();
  await parts(page).getByLabel("Tell me when").selectOption("it disappears or comes back");
  await expect(parts(page).getByLabel("May disappear")).toHaveCount(0);
  await expect(page.getByLabel("How to load the page")).toHaveCount(0);
  await expect(page.getByText("The page is always loaded in the browser, because of what you're watching.")).toBeVisible();
  // The same proposal when it's chosen here. And a word is no number.
  await parts(page).getByLabel("Tell me when").selectOption("it no longer contains");
  await expect(parts(page).getByLabel("May disappear")).toBeChecked();
  await expect(parts(page).getByLabel("Word", { exact: true })).toHaveValue("");
});

test("a part that can't be found is picked again, and keeps its rule", async ({ page }) => {
  const site = await open(page);
  await tapOn(page, "€50.00");
  await chooser(page).getByLabel("it falls below").click();
  await chooser(page).getByLabel("Number", { exact: true }).fill("45");
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click();
  await done(page);
  const id = await start(page);
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 40_000 }).not.toBeNull();
  await site.shows(shop().replace('id="price"', 'id="cost"').replace("<main>", "<section>"));
  await check(page, id);
  await page.reload();
  await page.getByRole("link", { name: "Pick it again" }).click();
  await expect(chooser(page).getByText("Tap on “Price” to pick it again.")).toBeVisible({ timeout: 40_000 });
  await tapOn(page, "€50.00");
  // News about anything draws the screen again, which must not start over.
  await page.request.post(`/api/watches/${id}/check`);
  await expect.poll(async () => (await readWatch(page, id)).checking, { timeout: 40_000 }).toBe(false);
  await page.waitForTimeout(3000);
  await chooser(page).getByRole("button", { name: "Watch this" }).click();
  await expect(chooser(page)).toHaveCount(0);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page).toHaveURL(new RegExp(`/watches/${id}$`));
  expect((await readWatch(page, id)).areas).toMatchObject([{ name: "Price", selector: "#cost", rule: "below", wanted: "45" }]);
});

test("folding, unfolding and turning the phone keep the selection", async ({ page }) => {
  await page.setViewportSize(SIZES["720"]);
  await open(page);
  await tapOn(page, "€50.00");
  await chooser(page).getByLabel("it falls below").click();
  await chooser(page).getByLabel("Number", { exact: true }).fill("45");
  for (const size of [SIZES["280"], ALL_SIZES["653 × 280"], SIZES["720"]]) {
    await page.setViewportSize(size);
    await expect(chooser(page).getByText("Selected: €50.00")).toBeVisible();
    await expect(chooser(page).getByLabel("Number", { exact: true })).toHaveValue("45");
  }
  await page.setViewportSize(SIZES["280"]);
  await chooser(page).getByRole("button", { name: "Show the page" }).click();
  await expect(chooser(page).getByLabel("Number", { exact: true })).toBeHidden();
  await chooser(page).getByRole("button", { name: "Show the choices" }).click();
  await expect(chooser(page).getByLabel("Number", { exact: true })).toHaveValue("45");
  await chooser(page).getByRole("button", { name: "Show the page" }).click();
  await tapOn(page, "Free delivery"); // and it unfolds by itself
  await expect(chooser(page).getByRole("radio", { name: "it contains", exact: true })).toBeVisible();
});

test("the chooser is right at every size", async ({ page }) => {
  test.setTimeout(240_000);
  const errors = watchForErrors(page);
  await open(page, `${shop()}<p>${"unbreakable".repeat(40)}</p>`);
  await pick(page, "€50.00");
  await tapOn(page, "€1.299");
  await chooser(page).getByLabel("it falls below").click();
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click(); // with what's missing
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const [name, viewport] of Object.entries(ALL_SIZES)) {
      await page.setViewportSize(viewport);
      await checkScreen(page, { largeText: colorScheme === "light" });
      // Nothing may be out of reach: the page and the button both have to be there.
      await chooser(page).getByRole("button", { name: "Add", exact: true }).scrollIntoViewIfNeeded();
      await expect(chooser(page).getByRole("button", { name: "Add", exact: true }), name).toBeInViewport({ ratio: 1 });
      const picture = (await chooser(page).getByRole("group", { name: "Picture of the page" }).boundingBox())!;
      expect(picture.height, name).toBeGreaterThan(80);
    }
  }
  await restyle(page, "");
  await page.setViewportSize(SIZES["280"]);
  await chooser(page).getByRole("button", { name: "Show the page" }).click();
  await checkScreen(page);
  expect(errors).toEqual([]);
});
