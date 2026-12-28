import { expect, test, type Page } from "@playwright/test";

import { forgetPictures } from "./database.ts";
import { checkScreen, watchForErrors } from "./screens.ts";
import { addWatch, check, chooser, done, openChooser, parts, readWatch, signUp, tapOn, WatchedPage } from "./testsite.ts";
import { ALL_SIZES, SIZES } from "../sizes.ts";

test.beforeEach(({ page }) => signUp(page));
test.setTimeout(240_000);

type Shown = { picture?: string; banner?: string; price?: string; more?: string };
const shop = ({ picture = "/picture/lamp?sig=1", banner = "#def", price = "€49.00", more = "" }: Shown = {}) => `<title>Lamps</title>
  <body style="margin:0;font:20px sans-serif"><main><h1 style="margin:0;height:60px">Lamps</h1>
  <div id="banner" style="width:600px;height:300px;background:${banner}">Winter sale</div>
  <img id="lamp" src="${picture}" width="300" height="300" alt="Desk lamp"><p>Price: <b id="price">${price}</b></p>
  <div style="height:2500px;background:linear-gradient(#fff,#cde)">Far down</div></main>${more}`;

const level = (page: Page, name: string) => chooser(page).getByRole("group", { name: "How much has to change?" }).getByRole("radio", { name });
const box = (page: Page) => chooser(page).getByRole("group", { name: /^Box, / });
const place = async (page: Page) => (await box(page).getAttribute("data-box"))!.split(",").map(Number);
const chosen = (page: Page) => chooser(page).getByRole("list", { name: "Already chosen" }).getByRole("listitem");
const add = (page: Page) => chooser(page).getByRole("button", { name: "Add", exact: true });
const field = (page: Page, name: string) => chooser(page).getByRole("spinbutton", { name });
const draw = (page: Page) => chooser(page).getByRole("button", { name: "Draw a box" });

async function open(page: Page, html = shop()): Promise<WatchedPage> {
  const site = new WatchedPage();
  await site.shows(html);
  await openChooser(page, site.url);
  return site;
}

async function start(page: Page): Promise<string> {
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  const id = page.url().split("/").at(-1)!;
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 90_000 }).not.toBeNull();
  return id;
}

const told = async (page: Page) => (await (await page.request.get("/api/changes")).json()).changes.map((change: { description: string }) => change.description);

/** Drags something with a finger or the mouse, in pixels of the screen. */
async function drag(page: Page, from: { x: number; y: number }, by: [number, number], touch: boolean) {
  if (!touch) {
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    for (let i = 1; i <= 5; i++) await page.mouse.move(from.x + (by[0] * i) / 5, from.y + (by[1] * i) / 5);
    await page.mouse.up();
    return;
  }
  const client = await page.context().newCDPSession(page);
  const send = (type: "touchStart" | "touchMove" | "touchEnd", i = 0) =>
    client.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x: from.x + (by[0] * i) / 5, y: from.y + (by[1] * i) / 5 }] });
  await send("touchStart");
  for (let i = 1; i <= 5; i++) await send("touchMove", i);
  await send("touchEnd");
}

const middle = async (locator: ReturnType<Page["locator"]>) => {
  const { x, y, width, height } = (await locator.boundingBox())!;
  return { x: x + width / 2, y: y + height / 2 };
};
const corner = (page: Page, name: string) => chooser(page).locator(`[data-corner=${name}]`);

test.describe("on a folded phone", () => {
  test.use({ viewport: SIZES["280"], hasTouch: true, isMobile: true });

  test("a picture of a product, by touch", async ({ page }) => {
    const site = await open(page);
    await tapOn(page, "Desk lamp");
    await expect(chooser(page).getByText("Selected: Desk lamp")).toBeVisible();
    await expect(chooser(page).getByRole("radio", { name: "it's a different picture" })).toBeChecked();
    await add(page).tap();
    await expect(chosen(page)).toContainText("it's a different picture");
    await done(page);
    const id = await start(page);
    await site.shows(shop({ picture: "/picture/lamp?sig=2&size=250" }));
    await check(page, id);
    expect(await told(page)).toEqual([]);
    await site.shows(shop({ picture: "/picture/chair" }));
    await check(page, id);
    expect(await told(page)).toEqual(["Desk lamp is different"]);
  });

  test("a box, by touch", async ({ page }) => {
    const site = await open(page);
    await draw(page).tap();
    // The choices make room for drawing.
    await expect(chooser(page).getByRole("button", { name: "Use this box" })).toBeVisible();
    const first = await place(page);
    expect(first[2]).toBeGreaterThan(500);
    await drag(page, await middle(corner(page, "nw")), [-30, -20], true);
    const larger = await place(page);
    expect(larger[0]).toBeLessThan(first[0]);
    expect([larger[0] + larger[2], larger[1] + larger[3]]).toEqual([first[0] + first[2], first[1] + first[3]]);
    await drag(page, await middle(box(page)), [-60, -400], true);
    const moved = await place(page);
    expect(moved.slice(0, 2).every((n, i) => n <= larger[i])).toBe(true);
    expect(moved.slice(2)).toEqual(larger.slice(2));

    // Next to it, a finger scrolls the page.
    const frame = chooser(page).getByRole("group", { name: "Picture of the page" });
    const before = await frame.evaluate((e) => e.scrollTop);
    const seen = (await frame.boundingBox())!;
    await drag(page, { x: seen.x + seen.width - 12, y: seen.y + seen.height - 80 }, [0, -120], true);
    await expect.poll(() => frame.evaluate((e) => e.scrollTop)).toBeGreaterThan(before);
    expect(await place(page)).toEqual(moved);

    await chooser(page).getByRole("button", { name: "Use this box" }).tap();
    await expect(chooser(page).getByText(`${moved[2]} × ${moved[3]} pixels`)).toBeVisible();
    await expect(level(page, "Clearly")).toBeChecked();
    await add(page).tap();
    await expect(chosen(page)).toContainText("it looks clearly different");
    await done(page);
    await expect(parts(page)).toContainText(`${moved[2]} × ${moved[3]} pixels on the page`);
    const id = await start(page);
    expect((await readWatch(page, id)).areas[0]).toMatchObject({ box: moved, rule: "looks", wanted: "clearly", selector: null });
    await site.shows(shop({ banner: "#d00" }));
    await check(page, id);
    expect(await told(page)).toEqual([expect.stringMatching(/^Box looks different \(\d+%\)$/)]);
  });
});

test.describe("on a computer", () => {
  test.use({ viewport: SIZES["1280"] });

  test("a box with the mouse, the keyboard and the fields", async ({ page }) => {
    await open(page);
    await draw(page).click();
    await expect(box(page)).toBeVisible();
    const picture = (await page.getByRole("img", { name: "The page" }).boundingBox())!;
    const scale = picture.width / 1280;
    // A click next to it isn't meant to draw another one.
    const first = await place(page);
    await drag(page, { x: picture.x + 10 * scale, y: picture.y + 70 * scale }, [3, 2], false);
    expect(await place(page)).toEqual(first);
    // A new one, over the banner
    await drag(page, { x: picture.x + 10 * scale, y: picture.y + 70 * scale }, [600 * scale, 300 * scale], false);
    const drawn = await place(page);
    [10, 70, 600, 300].forEach((n, i) => expect(Math.abs(drawn[i] - n)).toBeLessThanOrEqual(3));
    await drag(page, await middle(corner(page, "se")), [50 * scale, 0], false);
    expect(Math.abs((await place(page))[2] - 650)).toBeLessThanOrEqual(4);

    await box(page).focus();
    const [x, y, width, height] = await place(page);
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("Alt+ArrowDown");
    await page.keyboard.press("Shift+ArrowDown");
    await page.keyboard.press("Shift+ArrowLeft");
    expect(await place(page)).toEqual([x + 10, y + 1, width - 10, height + 10]);
    await expect(chooser(page).getByRole("status").filter({ hasText: `Box, ${width - 10} by ${height + 10}` })).toHaveCount(1);

    await chooser(page).getByText("Exact place").click();
    await field(page, "From the top").fill("2500");
    await field(page, "Height").fill("9999"); // impossible, so it's kept as it was
    await expect(field(page, "Height")).toHaveAttribute("aria-invalid", "true");
    await field(page, "Width").fill("400");
    expect(await place(page)).toEqual([x + 10, 2500, 400, height + 10]);
    await expect(box(page)).toBeInViewport(); // the page goes there

    await level(page, "Very").check();
    await add(page).click();
    await expect(chosen(page)).toContainText("it looks very different");
    // Nothing is selected any more, and tapping works as always.
    await expect(box(page)).toHaveCount(0);
    await tapOn(page, "Desk lamp");
    await expect(chooser(page).getByText("Selected: Desk lamp")).toBeVisible();
  });

  test("folding the window keeps the box", async ({ page }) => {
    await open(page);
    await draw(page).click();
    const before = await place(page);
    await page.setViewportSize(SIZES["280"]);
    await expect(box(page)).toBeVisible();
    expect(await place(page)).toEqual(before);
    await chooser(page).getByRole("button", { name: "Tap on a part instead" }).or(chooser(page).getByRole("button", { name: "Use this box" })).first().click();
  });

  test("changing a box and its level", async ({ page }) => {
    await open(page);
    await draw(page).click();
    await add(page).click();
    await chosen(page).getByRole("button", { name: "Change Box" }).click();
    await expect(box(page)).toBeVisible();
    await box(page).focus();
    await page.keyboard.press("ArrowDown");
    const moved = await place(page);
    await level(page, "A little").check();
    await chooser(page).getByRole("button", { name: "Save" }).click();
    await expect(chosen(page)).toHaveCount(1);
    await expect(chosen(page)).toContainText("it looks a little different");
    await done(page);
    await parts(page).getByLabel("How much has to change?").selectOption("Very");
    const id = await start(page);
    expect((await readWatch(page, id)).areas[0]).toMatchObject({ box: moved, wanted: "very" });
  });

  test("a box that isn't on the page any more is drawn again", async ({ page }) => {
    const site = new WatchedPage();
    await site.shows(shop());
    const id = await addWatch(page, site, { areas: [{ name: "Box", selector: null, box: [0, 3000, 300, 100], rule: "looks", wanted: "very" }] as never });
    await site.shows("<h1>Lamps</h1>");
    await check(page, id);
    await page.goto(`/watches/${id}`);
    await expect(page.getByText("Can't find “Box”")).toBeVisible();
    await page.getByRole("link", { name: "Pick it again" }).click();
    await expect(chooser(page).getByText("Draw “Box” again.")).toBeVisible({ timeout: 40_000 });
    await expect(box(page)).toBeVisible();
    await chooser(page).getByRole("button", { name: "Watch this" }).click();
    await expect(chooser(page)).toHaveCount(0);
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
    const { areas } = await readWatch(page, id);
    expect(areas).toHaveLength(1);
    expect(areas[0]).toMatchObject({ name: "Box", rule: "looks", wanted: "very" });
    expect(areas[0].box[1]).toBeLessThan(800);
  });

  test("what moves is said, and hiding it helps", async ({ page }) => {
    const slides = `<div class="slides" style="width:400px;height:200px">Offers</div>
      <script>let i = 0; setInterval(() => document.querySelector(".slides").style.background = "hsl(" + i++ * 47 + " 90% 50%)", 400)</script>`;
    await open(page, shop().replace("Winter sale", slides));
    const warning = chooser(page).getByText("This moves by itself, so it can't be compared.");
    await draw(page).click();
    await chooser(page).getByText("Exact place").click();
    for (const [name, value] of [["From the left", "0"], ["From the top", "0"], ["Width", "600"], ["Height", "400"]]) await field(page, name).fill(value);
    await expect(warning).toBeVisible({ timeout: 20_000 });
    await chooser(page).getByRole("radio", { name: "Get it ready" }).check();
    await expect(chooser(page).getByText(/Opening the page…/)).toHaveCount(0, { timeout: 40_000 });
    await chooser(page).getByRole("button", { name: "Hide a part" }).click();
    await tapOn(page, "Offers");
    await chooser(page).getByRole("button", { name: "Hide this" }).click();
    await expect(chooser(page).getByRole("list", { name: "Before every check" }).getByRole("listitem")).toHaveCount(1, { timeout: 20_000 });
    await chooser(page).getByRole("radio", { name: "Choose", exact: true }).check();
    await expect(box(page)).toBeVisible(); // it's still there
    await expect(warning).toHaveCount(0);
  });

  test("something too tall says so", async ({ page }) => {
    await open(page, `<main><div id="tall" style="height:4500px;background:#def"><img src="/picture/lamp" width="600" height="4400" alt="Poster"></div></main>`);
    await tapOn(page, "Poster");
    await expect(chooser(page).getByText("This is too tall to compare as a picture.")).toBeVisible();
    await expect(chooser(page).getByRole("radio", { name: "it looks different" })).toHaveCount(0);
  });
});

test("the chooser with a box at every size", async ({ page }) => {
  test.setTimeout(240_000);
  const errors = watchForErrors(page);
  await open(page);
  await draw(page).click();
  for (const size of Object.values(ALL_SIZES)) {
    await page.setViewportSize(size);
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      const folded = chooser(page).getByRole("button", { name: "Use this box" });
      if (await folded.isVisible()) {
        await checkScreen(page);
        await folded.click();
      }
      await checkScreen(page, { largeText: colorScheme === "dark" });
    }
  }
  expect(errors).toEqual([]);
});

test.describe("what has changed", () => {
  const areas = [
    { name: "Banner", selector: "#banner", exact: true, rule: "looks", wanted: "little" },
    { name: "Lamp", selector: "#lamp", exact: true, rule: "replaced" },
    { name: "Price", selector: "#price" },
  ] as never;

  test("before and after are shown, with the place marked", async ({ page }) => {
    const site = new WatchedPage();
    await site.shows(shop());
    const id = await addWatch(page, site, { areas });
    await page.goto(`/watches/${id}`);
    await expect(page.getByRole("img", { name: "Banner, as it was last" })).toBeVisible();
    await expect(page.getByText("Tells you when it looks a little different")).toBeVisible();
    const badge = '<i style="display:block;width:100px;height:100px;background:#d00">';
    await site.shows(shop({ price: "€44.00", picture: "/picture/chair" }).replace("Winter sale", badge));
    await check(page, id);
    await page.goto("/");
    await page.getByRole("link", { name: /Banner looks different \(\d%\) and 2 more/ }).click();
    const part = (name: string) => page.getByRole("region", { name });
    for (const name of ["Banner", "Lamp"]) {
      for (const side of ["before", "after"]) {
        const picture = part(name).getByRole("img", { name: `${name} ${side} the change` });
        await expect(picture).toBeVisible();
        const address = (await picture.locator("image").getAttribute("href"))!;
        expect((await page.request.get(address)).headers()["content-type"]).toBe("image/jpeg");
      }
    }
    await expect(part("Banner").locator("rect")).toHaveCount(2); // one in each
    await expect(part("Lamp").locator("rect")).toHaveCount(0);
    await expect(page.locator("del")).toContainText("49");
    await expect(page.locator("ins")).toContainText("44");
    const [opened] = await Promise.all([page.context().waitForEvent("page"), part("Banner").getByRole("link", { name: "Open Banner before the change" }).click()]);
    await expect(opened).toHaveURL(/\/api\/pictures\//);

    // On the list of watches there's no text to show.
    await page.goto("/watches");
    await expect(page.getByText("Empty now")).toHaveCount(0);
  });

  test("a tall one starts at what is different, and pictures that aren't kept any more say so", async ({ page }) => {
    const site = new WatchedPage();
    const tall = (colour: string) => `<body style="margin:0"><div id="banner" style="width:900px;height:3500px;background:#def"><div style="height:2500px"></div><p style="margin:0;height:300px;background:${colour}">Offers</p></div>`;
    await site.shows(tall("#d00"));
    const id = await addWatch(page, site, { areas: [{ name: "Banner", selector: "#banner", exact: true, rule: "looks", wanted: "clearly" }] as never });
    await site.shows(tall("#00d"));
    await check(page, id);
    const change = (await (await page.request.get("/api/changes")).json()).changes[0].id;
    await page.goto(`/changes/${change}`);
    const region = page.getByRole("region", { name: "Banner" });
    await expect(region.locator("rect").first()).toBeInViewport({ ratio: 0.5 });
    expect((await region.getByRole("link").first().boundingBox())!.height).toBeLessThanOrEqual(520);
    await forgetPictures();
    await page.reload();
    await expect(region.getByText("These pictures aren't kept any more.")).toBeVisible();
  });

  test("something in the way leads to getting the page ready", async ({ page }) => {
    const site = new WatchedPage();
    const text = `<p>${"Something to read. ".repeat(30)}</p>`;
    await site.shows(shop({ more: text }));
    const id = await addWatch(page, site, { areas });
    await site.shows(shop({ price: "€44.00", more: `${text}<div class="pop" style="position:fixed;inset:0;background:#fff;z-index:9"><button onclick="this.closest('.pop').remove()">No thanks</button></div>` }));
    await check(page, id);
    await page.goto(`/watches/${id}`);
    await expect(page.getByText("Something is in the way of “Banner”")).toBeVisible();
    await expect(page.getByRole("link", { name: /Price: €49.00 → €44.00/ })).toBeVisible(); // the rest goes on
    await page.getByRole("link", { name: "Get it ready again" }).click();
    await expect(chooser(page).getByRole("radio", { name: "Get it ready" })).toBeChecked({ timeout: 40_000 });
    await expect(chooser(page).getByText("Something is in the way. Close it first.")).toBeVisible({ timeout: 40_000 });
    await chooser(page).getByRole("list", { name: "What can be tapped" }).getByRole("button", { name: "No thanks" }).click();
    await expect(chooser(page).getByRole("list", { name: "Before every check" }).getByRole("listitem")).toHaveCount(1, { timeout: 20_000 });
    await done(page);
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
    await expect.poll(async () => (await readWatch(page, id)).areas[0].picture_id, { timeout: 60_000 }).not.toBeNull();
    expect((await readWatch(page, id)).problem).toBeNull();
  });
});
