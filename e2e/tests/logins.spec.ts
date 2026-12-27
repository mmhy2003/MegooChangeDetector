import { randomBytes } from "node:crypto";
import { expect, test, type Locator, type Page } from "@playwright/test";

import { checkScreen, watchForErrors } from "./screens.ts";
import { check, order, readWatch, signUp, WatchedPage } from "./testsite.ts";
import { SIZES } from "../sizes.ts";

const SITE = "http://testsite:8000";
const PASSWORD = "correct horse";

test.use({ viewport: SIZES["280"], hasTouch: true });
test.setTimeout(120_000);
test.beforeEach(async ({ page }) => signUp(page));

/** Someone with an account at the test site. */
class Person {
  readonly name = `demo-${randomBytes(5).toString("hex")}`;

  async change(what: object) {
    const response = await fetch(`${SITE}/control/user`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: this.name, ...what }),
    });
    expect(response.status).toBe(204);
  }
}

const picture = (page: Page) => page.getByRole("button", { name: /^The site/ });
const saveButton = (page: Page) => page.getByRole("button", { name: "Save session" });

/** Where things are in the forms of the test site, in a window of this width. They're one under another. */
async function tapAt(page: Page, y: number, x = 0.5) {
  const box = (await picture(page).boundingBox())!;
  await page.touchscreen.tap(box.x + box.width * x, box.y + y);
}

const address = (page: Page) => page.getByTestId("address");

async function openBrowser(page: Page) {
  await expect(picture(page).locator("img")).toHaveJSProperty("complete", true, { timeout: 30_000 });
  await expect.poll(() => picture(page).locator("img").evaluate((image: HTMLImageElement) => image.naturalWidth), { timeout: 30_000 }).toBeGreaterThan(100);
}

/** Fills in the usual form of the test site with taps and keys: heading, username, password, button. */
async function signIn(page: Page, person: Person, top = 0) {
  await expect(address(page)).toContainText(/\/(login|popup)/, { timeout: 20_000 }); // not the empty page before it
  await page.waitForTimeout(1000);
  await tapAt(page, top + 132);
  await expect(typing(page)).toBeFocused();
  await page.keyboard.type(person.name);
  await page.waitForTimeout(300);
  await tapAt(page, top + 226);
  await expect(typing(page)).toHaveAttribute("type", "password");
  await page.keyboard.type(PASSWORD);
  await page.keyboard.press("Enter");
}

const typing = (page: Page) => page.getByLabel("Type into the site");

async function addLogin(page: Page, name: string, url: string) {
  await page.goto("/logins");
  await page.getByRole("link", { name: "Add a login" }).first().click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Sign-in address").fill(url);
  await page.getByRole("button", { name: "Open the site" }).click();
  await expect(page).toHaveURL(/\/logins\/[0-9a-f-]{36}\/sign-in/);
  await openBrowser(page);
  return page.url().split("/")[4];
}

async function saveAndFinish(page: Page) {
  await saveButton(page).click();
  await expect(page.getByText(/^Signed in\./)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Done" }).click();
}

/** A login that's ready, with one watch. */
async function watching(page: Page, person: Person, kind = "cookie") {
  const login = await addLogin(page, "Shop", `${SITE}/${kind}/login`);
  await signIn(page, person);
  await expect(address(page)).toContainText("/orders", { timeout: 15_000 });
  await saveAndFinish(page);
  const areas = [{ name: "Delivery date", selector: "#delivery-date" }];
  const data = { url: `${SITE}/${kind}/orders`, name: "Order 1", areas, login_id: login };
  const { id } = await (await page.request.post("/api/watches", { data })).json();
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 60_000 }).not.toBeNull();
  return { login, id };
}

test("add a login, sign in with taps, and watch a page behind it", async ({ page }) => {
  const person = new Person();
  await page.goto("/logins");
  await expect(page.getByRole("heading", { name: "No saved logins" })).toBeVisible();
  const { login, id } = await watching(page, person);
  expect((await readWatch(page, id)).areas[0].text).toBe("14 January");
  await page.goto("/logins");
  await expect(page.getByRole("listitem").filter({ hasText: "Shop" })).toContainText("Signed in");
  await page.goto(`/logins/${login}`);
  await expect(page.getByRole("link", { name: "Order 1" })).toHaveAttribute("href", `/watches/${id}`);
});

test("a dropdown and a pop-up", async ({ page }) => {
  const person = new Person();
  await addLogin(page, "Trade", `${SITE}/tricky/login`);
  await page.waitForTimeout(500);
  await tapAt(page, 132);
  await page.getByRole("button", { name: "Europe" }).click({ timeout: 10_000 });
  await page.waitForTimeout(300);
  await tapAt(page, 194);
  await expect(address(page)).toContainText("/tricky/popup", { timeout: 10_000 });
  await signIn(page, person);
  await expect(address(page)).toContainText("/tricky/orders", { timeout: 15_000 });
});

test("locking the phone and unfolding it keep what was typed", async ({ page }) => {
  const person = new Person();
  await addLogin(page, "Shop", `${SITE}/cookie/login`);
  await page.waitForTimeout(500);
  await tapAt(page, 132);
  await page.keyboard.type(person.name.slice(0, 7));
  await page.waitForTimeout(500);
  const image = picture(page).locator("img");
  const before = await image.getAttribute("src");
  await page.evaluate(() => (window as unknown as { megooDropConnection(): void }).megooDropConnection());
  await expect.poll(() => image.getAttribute("src"), { timeout: 15_000 }).not.toBe(before);
  await page.setViewportSize(SIZES["720"]);
  await expect.poll(() => image.evaluate((i: HTMLImageElement) => i.naturalWidth), { timeout: 15_000 }).toBe(1440);
  await page.waitForTimeout(500);
  await tapAt(page, 132);
  await page.keyboard.press("End");
  await page.keyboard.type(person.name.slice(7));
  await page.waitForTimeout(300);
  await tapAt(page, 226);
  await expect(typing(page)).toHaveAttribute("type", "password");
  await page.keyboard.type(PASSWORD);
  await page.keyboard.press("Enter");
  await expect(address(page)).toContainText("/orders", { timeout: 15_000 }); // the whole name was there
});

test("the session expires: the home screen asks, and signing in makes the watch go on", async ({ page }) => {
  const person = new Person();
  const { login, id } = await watching(page, person);
  await person.change({ expire: true });
  await page.goto("/");
  await page.request.post(`/api/watches/${id}/check`);
  const main = page.getByRole("region", { name: "All changes" });
  await expect(main.getByText("Signed you out")).toBeVisible({ timeout: 60_000 }); // by itself
  await expect(main.getByText("1 watch waits until you sign in again.")).toBeVisible();
  await checkScreen(page);
  await page.goto("/watches");
  await expect(page.getByText("Waits for you to sign in to Shop")).toBeVisible();
  await page.goto(`/watches/${id}`);
  await page.getByRole("link", { name: "Sign in" }).click();
  await expect(page).toHaveURL(new RegExp(`/logins/${login}/sign-in`));
  await openBrowser(page);
  await signIn(page, person);
  await expect(address(page)).toContainText("/orders", { timeout: 15_000 });
  await saveButton(page).click();
  await expect(page.getByText("Signed in. 1 watch is being checked.")).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page).toHaveURL(`/watches/${id}`);
  await expect(page.getByText("Waits for you")).toHaveCount(0);
  await check(page, id);
  expect((await readWatch(page, id)).problem).toBeNull();
});

test("sign in for me, turned on and off", async ({ page }) => {
  const person = new Person();
  const { login, id } = await watching(page, person);
  await page.goto(`/logins/${login}`);
  await page.getByRole("radio", { name: /Sign in for me/ }).check({ force: true });
  await page.getByLabel("Username").fill(person.name);
  await page.getByLabel("Password", { exact: true }).fill("wrong");
  await page.getByRole("button", { name: "Try it" }).click();
  await expect(page.getByText(/The site didn't let the app in/)).toBeVisible({ timeout: 60_000 });
  await page.getByLabel("Username").fill(person.name);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Try it" }).click();
  await expect(page.getByText(`Signs in as ${person.name}`)).toBeVisible({ timeout: 60_000 });
  await checkScreen(page);
  await person.change({ expire: true });
  await check(page, id);
  const state = async () => (await (await page.request.get(`/api/logins/${login}`)).json()).state;
  expect(await state()).toBe("ready");
  await page.getByRole("radio", { name: /Ask me/ }).check({ force: true });
  await expect.poll(async () => (await (await page.request.get(`/api/logins/${login}`)).json()).username).toBeNull();
});

test("a page that anyone can see can't be saved", async ({ page }) => {
  await addLogin(page, "Shop", `${SITE}/cookie/login`);
  await saveButton(page).click();
  await expect(page.getByText(/This page looks the same without signing in/)).toBeVisible({ timeout: 60_000 });
  await expect(saveButton(page)).toBeEnabled();
});

test("adding a login from the watch form keeps what was typed", async ({ page }) => {
  const person = new Person();
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill(`${SITE}/cookie/orders`);
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(page.getByText("This page looks like it needs you to sign in.")).toBeVisible({ timeout: 40_000 });
  await page.getByText("More options").click();
  await page.getByLabel("Tags").fill("Orders");
  await page.getByLabel("Login", { exact: true }).selectOption("Add a login…");
  await expect(page.getByLabel("Name of the login")).toHaveValue("testsite");
  await page.getByLabel("Sign-in address").fill(`${SITE}/cookie/login`);
  await page.getByRole("button", { name: "Open the site" }).click();
  await openBrowser(page);
  await signIn(page, person);
  await expect(address(page)).toContainText("/orders", { timeout: 15_000 });
  await saveAndFinish(page);
  // The page is loaded again, now signed in.
  await expect(page.getByRole("img", { name: "The page" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByLabel("Tags")).toHaveValue("Orders");
  await expect(page.getByLabel("How to load the page")).toHaveCount(0);
  await page.getByRole("button", { name: "Whole page" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("button", { name: "Done" }).click();
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  const watch = await readWatch(page, page.url().split("/").at(-1)!);
  expect([watch.login.name, watch.tags]).toEqual(["testsite", ["Orders"]]);
});

test("deleting a login says which watches are paused", async ({ page }) => {
  const { login, id } = await watching(page, new Person());
  await page.goto(`/logins/${login}`);
  await page.getByRole("button", { name: "Delete" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Order 1");
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL("/logins");
  expect(await readWatch(page, id)).toMatchObject({ paused: true, login: null });
});

test("two logins at once", async ({ page }) => {
  await addLogin(page, "Shop", `${SITE}/cookie/login`);
  await page.goto("/"); // left open
  await page.goto("/logins/new");
  await page.getByLabel("Name", { exact: true }).fill("Portal");
  await page.getByLabel("Sign-in address").fill(`${SITE}/local/login`);
  await page.getByRole("button", { name: "Open the site" }).click();
  await expect(page.getByText("You're still signing in to Shop.")).toBeVisible();
  await page.getByRole("button", { name: "Close it and go on" }).click();
  await openBrowser(page);
  await expect(address(page)).toContainText("/local/login");
});

test("going back with the browser's own button closes it", async ({ page }) => {
  await addLogin(page, "Shop", `${SITE}/cookie/login`);
  await page.goBack();
  await expect(page).toHaveURL("/logins/new");
  const { id } = await (await page.request.post("/api/logins", { data: { name: "Portal", sign_in_url: SITE } })).json();
  await expect.poll(async () => (await page.request.post(`/api/logins/${id}/browser`, { data: {} })).status()).toBe(202);
  await page.request.delete(`/api/logins/${id}/browser`);
});

test.describe("with a keyboard", () => {
  test.use({ viewport: SIZES["1280"], hasTouch: false });

  test("the keyboard gets in and out of the site", async ({ page }) => {
    const person = new Person();
    await addLogin(page, "Shop", `${SITE}/cookie/login`);
    await page.waitForTimeout(500);
    await picture(page).focus();
    await page.keyboard.press("Enter");
    await expect(typing(page)).toBeFocused();
    await page.keyboard.press("Tab");
    await page.keyboard.type(person.name);
    await page.keyboard.press("Tab");
    await page.keyboard.type(PASSWORD);
    await page.keyboard.press("Enter");
    await expect(address(page)).toContainText("/orders", { timeout: 15_000 });
    await page.keyboard.press("Escape");
    await expect(picture(page)).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(saveButton(page)).toBeFocused();
  });
});

test("the checker's door is closed from outside", async ({ request }) => {
  // The frontend answers as for every address that it doesn't know, and not the API.
  const response = await request.get("http://caddy/internal/login-browser/00000000-0000-0000-0000-000000000000", { maxRedirects: 0 });
  expect(response.status()).toBe(307);
  expect(response.headers().location).toMatch(/^\/sign-in\?next=%2Finternal/);
});

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme });
    test("the screens for logins are right at every size", async ({ page }) => {
      test.setTimeout(240_000);
      const errors = watchForErrors(page);
      const everySize = async (ready: () => Locator) => {
        const here = page.url();
        for (const size of Object.values(SIZES)) {
          await test.step(`${here}, ${size.width} px`, async () => {
            await page.setViewportSize(size);
            await expect(ready()).toBeVisible({ timeout: 30_000 });
            await checkScreen(page);
          });
        }
      };
      const id = await addLogin(page, "Supplier portal", `${SITE}/cookie/login`);
      await everySize(() => saveButton(page));
      await page.getByRole("button", { name: "Close" }).click();
      await expect(page).toHaveURL(`/logins/${id}`);
      await everySize(() => page.getByText("Not signed in yet"));
      await page.goto("/logins");
      await everySize(() => page.getByText("Supplier portal"));
      await page.goto("/logins/new");
      await everySize(() => page.getByLabel("Sign-in address"));
      expect(errors).toEqual([]);
    });
  });
}
