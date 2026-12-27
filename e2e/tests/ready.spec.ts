import { expect, test, type Page } from "@playwright/test";

import { checkScreen, watchForErrors } from "./screens.ts";
import { addWatch, check, chooser, done, openChooser, pick, readWatch, signUp, tapOn, WatchedPage } from "./testsite.ts";
import { ALL_SIZES, SIZES } from "../sizes.ts";

test.beforeEach(({ page }) => signUp(page));
test.setTimeout(150_000);

const SITE = "http://testsite:8000";
const POPUP = `<div class="pop" style="position:fixed;inset:0;background:#fffd;z-index:9;padding:120px 300px">
  <h2>10% off</h2><button style="font-size:40px" onclick="this.closest('.pop').remove()">No thanks</button></div>`;
const COOKIES = `<x-cookies></x-cookies><script>{ const root = document.querySelector("x-cookies").attachShadow({ mode: "open" });
  root.innerHTML = '<div style="position:fixed;bottom:0;left:0;width:100%;height:100px;background:#ddd"><button style="font-size:40px">Accept all</button></div>';
  root.querySelector("button").onclick = () => document.querySelector("x-cookies").remove(); }</script>`;
const MORE = `<button style="font-size:40px" onclick="list.insertAdjacentHTML('beforeend', '<li>Sofa €300</li>'); this.remove()">Show more</button>`;
const ADVERT = `<div class="ad-slot" style="width:600px;height:150px;background:#fc9"><p style="margin:0;width:300px">Buy shoes</p></div>`;

const shop = (rest = POPUP + COOKIES, entries = "<li>Chair €60</li>") => `<title>Offers</title><body style="margin:0;font:30px sans-serif">
  <main><h1>Offers</h1>${ADVERT}<ul id="list">${entries}</ul>${MORE}<a href="${SITE}/count/details">Details</a></main>${rest}`;

const mode = (page: Page, name: "Get it ready" | "Choose") => chooser(page).getByRole("radio", { name });
const steps = (page: Page) => chooser(page).getByRole("list", { name: "Before every check" }).getByRole("listitem");
const status = (page: Page) => chooser(page).getByRole("status");
const calm = (page: Page) => expect(chooser(page).getByText(/Tapping…|One moment…|Opening the page…/)).toHaveCount(0, { timeout: 40_000 });

async function site(html = shop()): Promise<WatchedPage> {
  const site = new WatchedPage();
  await site.shows(html);
  return site;
}

/** Goes to the side for getting ready, and waits until the page is open. */
async function getReady(page: Page) {
  await mode(page, "Get it ready").check();
  await calm(page);
}

/** Taps on a place of the whole page, in pixels of the page. */
async function tapAt(page: Page, x: number, y: number) {
  const picture = page.getByRole("img", { name: "The page" });
  const scale = (await picture.boundingBox())!.width / 1280;
  await picture.click({ position: { x: x * scale, y: y * scale } });
}

/** Uses the list of what can be tapped. */
async function use(page: Page, words: string) {
  await chooser(page).getByRole("list", { name: "What can be tapped" }).getByRole("button", { name: words, exact: true }).click();
  await calm(page);
}

test.describe("on a folded phone", () => {
  test.use({ viewport: SIZES["280"], hasTouch: true, isMobile: true });

  test("a popup, a cookie bar and Show more, by touch", async ({ page }) => {
    const shown = await site();
    await openChooser(page, shown.url);
    await expect(mode(page, "Get it ready")).toBeChecked();
    await expect(chooser(page).getByText("Something is in the way. Close it first.")).toBeVisible();
    await calm(page);
    // Both in one row, or there's hardly any room left for the page.
    const [side, button] = [mode(page, "Choose"), chooser(page).getByRole("button", { name: "Done" })];
    expect(Math.abs((await side.boundingBox())!.y - (await button.boundingBox())!.y)).toBeLessThan(10);
    await tapOn(page, "No thanks");
    await expect(steps(page)).toHaveCount(1, { timeout: 20_000 });
    await expect(steps(page).nth(0)).toContainText("Tap “No thanks”");
    await expect(steps(page).nth(0).getByRole("combobox")).toHaveValue("if it's there");
    await expect(chooser(page).getByText("Something is in the way.")).toHaveCount(0);
    await tapAt(page, 100, 725); // the bar is in a web component
    await expect(steps(page)).toHaveCount(2, { timeout: 20_000 });
    await tapOn(page, "Show more");
    await expect(steps(page)).toHaveCount(3, { timeout: 20_000 });
    await expect(steps(page).nth(2).getByRole("combobox")).toHaveValue("has to be there");

    await chooser(page).getByRole("button", { name: "Choose what to watch" }).tap();
    await expect(mode(page, "Choose")).toBeChecked();
    await tapOn(page, "Sofa €300");
    await chooser(page).getByRole("button", { name: "Larger" }).tap();
    await chooser(page).getByRole("button", { name: "Add", exact: true }).tap();
    await done(page);
    await expect(page.getByRole("list", { name: "Before every check" }).getByRole("listitem")).toHaveCount(3);
    await page.getByRole("button", { name: "Start watching" }).tap();
    await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
    const id = page.url().split("/").at(-1)!;
    await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 60_000 }).not.toBeNull();
    const watch = await readWatch(page, id);
    expect(watch.steps.map((step: { words: string }) => step.words)).toEqual(["No thanks", "Accept all", "Show more"]);
    expect(watch.areas[0].text).toBe("Chair €60\nSofa €300");
    await shown.shows(shop(COOKIES));
    await check(page, id);
    expect((await (await page.request.get("/api/changes")).json()).changes).toEqual([]);
    await shown.shows(shop(POPUP, "<li>Lamp €20</li><li>Chair €60</li>"));
    await check(page, id);
    await page.reload();
    await expect(page.getByText(/^New in .*: “Lamp €20”$/)).toBeVisible();
    await expect(page.getByRole("list", { name: "Before every check" }).getByRole("listitem").nth(1)).toContainText("last needed at");
  });
});

test("the same with only the keyboard", async ({ page }) => {
  const shown = await site();
  await openChooser(page, shown.url);
  await calm(page);
  const tabTo = async (role: "button" | "radio", name: string) => {
    const wanted = chooser(page).getByRole(role, { name, exact: true });
    for (let i = 0; i < 40; i++) {
      if (await wanted.first().evaluate((e) => e === document.activeElement).catch(() => false)) return;
      await page.keyboard.press("Tab");
    }
    throw new Error(`Tab doesn't reach ${name}`);
  };
  for (const words of ["No thanks", "Accept all", "Show more"]) {
    await tabTo("button", words);
    await page.keyboard.press("Enter");
    await expect(steps(page).filter({ hasText: words })).toHaveCount(1, { timeout: 20_000 });
    await expect(chooser(page).locator(":focus")).toBeVisible();
  }
  await tabTo("button", "Choose what to watch");
  await page.keyboard.press("Enter");
  await expect(mode(page, "Choose")).toBeChecked();
});

test("hide an advert, and remove that again", async ({ page }) => {
  const shown = await site(shop(""));
  await openChooser(page, shown.url);
  await expect(mode(page, "Choose")).toBeChecked(); // nothing is in the way
  await getReady(page);
  await expect(chooser(page).getByText("Use the page as you normally would.")).toBeVisible();
  await chooser(page).getByRole("button", { name: "Hide a part" }).click();
  await tapOn(page, "Buy shoes");
  await expect(chooser(page).getByText("Selected: Buy shoes")).toBeVisible();
  await chooser(page).getByRole("button", { name: "Larger" }).click();
  await chooser(page).getByRole("button", { name: "Smaller" }).click();
  await chooser(page).getByRole("button", { name: "Larger" }).click();
  await chooser(page).getByRole("button", { name: "Hide this" }).click();
  await expect(steps(page)).toHaveCount(1, { timeout: 20_000 });
  await expect(steps(page)).toContainText("Hide “Buy shoes”");
  await calm(page);
  const texts = () => page.getByRole("img", { name: "The page" }).evaluate((image) => image.closest<HTMLElement>("[data-elements]")!.dataset.elements!);
  expect(await texts()).not.toContain("Buy shoes");
  await steps(page).getByRole("button", { name: /^Remove/ }).click();
  await expect(steps(page)).toHaveCount(0, { timeout: 20_000 });
  await calm(page);
  expect(await texts()).toContain("Buy shoes");
  await chooser(page).getByRole("button", { name: "Hide a part" }).click();
  await chooser(page).getByRole("button", { name: "Cancel" }).click();
  await expect(chooser(page).getByRole("button", { name: "Hide a part" })).toBeVisible();
});

test("a risky tap asks, and so does one that leads elsewhere", async ({ page }) => {
  const order = `<main style="font:40px sans-serif"><p>Bike</p><button style="font-size:40px" onclick="this.outerHTML = '<p>Ordered</p>'">Order now</button>
    <a href="${SITE}/count/details">Details</a></main>`;
  const shown = await site(`<title>Bike</title>${order}`);
  await openChooser(page, shown.url);
  await getReady(page);
  await use(page, "Order now");
  const question = chooser(page).getByRole("group", { name: "Question" });
  await expect(question).toContainText("“Order now” would be tapped again at every check. Keep this step?");
  await expect(question.getByRole("button").first()).toBeFocused();
  await question.getByRole("button", { name: "No" }).click();
  await calm(page);
  await expect(steps(page)).toHaveCount(0);
  await use(page, "Order now");
  await question.getByRole("button", { name: "Yes, tap it" }).click();
  await expect(steps(page)).toHaveCount(1, { timeout: 20_000 });
  await calm(page);

  await use(page, "Details");
  await expect(question).toContainText("This leads to another page. Watch that page instead?");
  await question.getByRole("button", { name: "Watch that page" }).click();
  await calm(page);
  await expect(steps(page)).toHaveCount(0);
  await done(page);
  await expect(page.getByLabel("Page", { exact: true })).toHaveValue(`${SITE}/count/details`);
});

test("hiding something around what's watched leaves that alone", async ({ page }) => {
  const shown = await site(shop(""));
  await openChooser(page, shown.url);
  await pick(page, "Buy shoes");
  await getReady(page);
  await chooser(page).getByRole("button", { name: "Hide a part" }).click();
  await tapOn(page, "Buy shoes");
  await chooser(page).getByRole("button", { name: "Larger" }).click();
  await chooser(page).getByRole("button", { name: "Hide this" }).click();
  await expect(steps(page)).toHaveCount(1, { timeout: 20_000 });
  await done(page);
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  const id = page.url().split("/").at(-1)!;
  await expect.poll(async () => (await readWatch(page, id)).areas[0].text, { timeout: 60_000 }).toBe("Buy shoes");
});

test("what can't be a step says why", async ({ page }) => {
  const shown = await site(`<title>x</title><body style="margin:0"><input style="width:600px;height:200px"><p style="height:500px;font-size:40px">Text</p>`);
  await openChooser(page, shown.url);
  await getReady(page);
  await tapAt(page, 100, 100);
  await expect(status(page).filter({ hasText: "Typing isn't possible here yet." })).toBeVisible({ timeout: 20_000 });
  await tapAt(page, 100, 300);
  await expect(status(page).filter({ hasText: "Nothing happened, so this isn't a step." })).toBeVisible({ timeout: 20_000 });
});

test("a step that fails leads from the watch's page back to getting ready", async ({ page }) => {
  const shown = await site(shop(""));
  const tap = { do: "tap", path: [{ selector: "#none" }], tag: "button", words: "Show more", label: "" };
  const id = await addWatch(page, shown, { areas: [{ name: "Offers", selector: "#list", rule: "added" }], steps: [tap] });
  await shown.shows(shop("").replace("Show more", "Load the rest"));
  await check(page, id);
  await page.goto(`/watches/${id}`);
  await expect(page.getByText("Can't tap “Show more”")).toBeVisible();
  await page.getByRole("link", { name: "Get it ready again" }).click();
  await expect(chooser(page).getByText("Can't tap “Show more”. Do it again, or remove the step.")).toBeVisible({ timeout: 60_000 });
  await calm(page);
  await steps(page).getByRole("button", { name: /^Remove/ }).click();
  await expect(steps(page)).toHaveCount(0, { timeout: 30_000 });
  await calm(page);
  await use(page, "Load the rest");
  await expect(steps(page)).toHaveCount(1);
  await done(page);
  await expect(page.getByText("All parts start over, without an alert.")).toBeVisible();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page).toHaveURL(new RegExp(`/watches/${id}$`));
  await expect.poll(async () => (await readWatch(page, id)).areas[0].text, { timeout: 60_000 }).toBe("Chair €60\nSofa €300");
  expect((await readWatch(page, id)).problem).toBeNull();
  expect((await (await page.request.get("/api/changes")).json()).changes).toEqual([]);
});

test("another window takes over, and the page can be opened again", async ({ page, context }) => {
  const shown = await site(shop(""));
  await openChooser(page, shown.url);
  await getReady(page);
  await use(page, "Show more");
  const other = await context.newPage();
  await openChooser(other, shown.url);
  await getReady(other);
  await expect(chooser(page).getByText("This page was opened somewhere else.")).toBeVisible({ timeout: 20_000 });
  await page.bringToFront();
  await chooser(page).getByRole("button", { name: "Open it again" }).click();
  await calm(page);
  await expect(steps(page)).toHaveCount(1); // and what was done stays
  await use(page, "Details");
  await expect(chooser(page).getByRole("group", { name: "Question" })).toBeVisible();
});

test("going back and forth keeps what was selected", async ({ page }) => {
  const shown = await site(shop(""));
  await openChooser(page, shown.url);
  await tapOn(page, "Chair €60");
  await getReady(page);
  await use(page, "Show more");
  await mode(page, "Choose").check();
  await expect(chooser(page).getByText("Selected: Chair €60")).toBeVisible();
  await mode(page, "Get it ready").check();
  await expect(chooser(page).getByText("Opening the page…")).toHaveCount(0); // it's still open
  await expect(steps(page)).toHaveCount(1);
  // Leaving closes it.
  await mode(page, "Choose").check();
  await pick(page, "Chair €60");
  await done(page);
  await page.getByRole("button", { name: "Choose parts" }).click();
  await mode(page, "Get it ready").check();
  await expect(chooser(page).getByText("Opening the page…")).toBeVisible();
});

test("a new address drops the steps", async ({ page }) => {
  const [shown, another] = [await site(shop("")), await site("<title>Another</title><p>Another page</p>")];
  await openChooser(page, shown.url);
  await getReady(page);
  await use(page, "Show more");
  await done(page);
  await expect(page.getByRole("list", { name: "Before every check" })).toBeVisible();
  await page.getByLabel("Page", { exact: true }).fill(another.url);
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(chooser(page)).toBeVisible({ timeout: 40_000 });
  await done(page);
  await expect(page.getByRole("list", { name: "Before every check" })).toHaveCount(0);
});

test("both sides are right at every size", async ({ page }) => {
  test.setTimeout(300_000);
  const errors = watchForErrors(page);
  const long = `<button style="font-size:40px">${"Unbreakable".repeat(8)}</button>`;
  const shown = await site(shop(long));
  await openChooser(page, shown.url);
  await getReady(page);
  await use(page, "Show more");
  await chooser(page).getByRole("button", { name: "Scroll to the end" }).click();
  await calm(page);
  await expect(steps(page)).toHaveCount(2);
  await use(page, "Details"); // a question is open as well
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const viewport of Object.values(ALL_SIZES)) {
      await page.setViewportSize(viewport);
      await checkScreen(page, { largeText: colorScheme === "light" });
    }
  }
  await page.setViewportSize(SIZES["280"]);
  await chooser(page).getByRole("button", { name: "No" }).click();
  await calm(page);
  await chooser(page).getByRole("button", { name: "Hide a part" }).click();
  await checkScreen(page);
  expect(errors).toEqual([]);
});
