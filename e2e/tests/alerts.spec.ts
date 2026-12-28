import { devices, expect, test, type Page } from "@playwright/test";

import { calls, connectTelegram, control, deliver, notifications, Phone, tap, tapNotification, TOKEN, write } from "./phone.ts";
import { checkScreen, watchForErrors } from "./screens.ts";
import { addWatch, check, order, readWatch, signUp, WatchedPage } from "./testsite.ts";
import { SIZES } from "../sizes.ts";

// The default test browser refuses notifications.
test.use({ channel: "chromium" });
test.setTimeout(90_000);
test.beforeEach(async ({ page }) => {
  await control("reset");
  await signUp(page);
});

const alerts = (page: Page) => page.getByRole("region", { name: "Alerts" });

async function turnOn(page: Page) {
  await page.goto("/settings/alerts");
  await alerts(page).getByRole("button", { name: "Turn on for this device" }).click();
  await expect(alerts(page).getByText("Chrome on Linux (this device)")).toBeVisible();
}

/** A watch whose page changes once. */
async function change(page: Page, settings = {}) {
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const id = await addWatch(page, site, settings);
  await site.shows(order("2 February"));
  await check(page, id);
  return { site, id };
}

test("turn on alerts, and a change arrives on the phone", async ({ page }) => {
  const phone = await Phone.in(page);
  await page.goto("/");
  await expect(page.getByText("Alerts are off.")).toBeVisible();
  await page.getByRole("link", { name: "Turn on" }).click();
  await expect(page).toHaveURL("/settings/alerts");
  await alerts(page).getByRole("button", { name: "Turn on for this device" }).click();
  await expect(alerts(page).getByText("Chrome on Linux (this device)")).toBeVisible();

  await change(page);
  const arrived = await phone.receives(page);
  expect(arrived).toMatchObject({ title: "Order 4821", body: "Delivery date: 14 January → 2 February" });
  await expect.poll(() => notifications(page)).toEqual([
    {
      title: "Order 4821",
      body: "Delivery date: 14 January → 2 February",
      tag: arrived.id,
      icon: "http://localhost/icons/icon-192.png",
      badge: "http://localhost/icons/badge-96.png",
    },
  ]);
  await page.goto("/");
  await expect(page.getByText("Alerts are off.")).toHaveCount(0);
  await expect(page.getByText("Not delivered")).toHaveCount(0);
});

test("tapping an alert opens the change, in the open window", async ({ page, context }) => {
  const phone = await Phone.in(page);
  await turnOn(page);
  await change(page);
  const { path } = await phone.receives(page);
  await page.goto("/watches");
  await expect.poll(() => notifications(page)).toHaveLength(1);
  await tapNotification(page);
  await expect(page).toHaveURL(path);
  await expect(page.getByRole("heading", { level: 1, name: /14 January → 2 February/ })).toBeVisible();
  expect(context.pages()).toHaveLength(1);
  expect(await notifications(page)).toEqual([]);
});

test("tapping an alert leaves a half-filled form alone", async ({ page }) => {
  await Phone.in(page);
  await turnOn(page);
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill("https://example.com/half");
  await deliver(page, JSON.stringify({ id: "1", title: "A", body: "B", path: "/watches" }));
  await expect.poll(() => notifications(page)).toHaveLength(1);
  await tapNotification(page);
  await expect.poll(() => notifications(page)).toHaveLength(0);
  await page.waitForTimeout(1000);
  await expect(page.getByLabel("Page", { exact: true })).toHaveValue("https://example.com/half");
});

test("the same alert twice shows once, and one that can't be read still shows", async ({ page }) => {
  await Phone.in(page);
  await turnOn(page);
  const alert = { id: "a", title: "Order 4821", body: "1 → 2", path: "/" };
  await deliver(page, JSON.stringify(alert));
  await deliver(page, JSON.stringify(alert));
  await expect.poll(() => notifications(page)).toHaveLength(1);
  await deliver(page, "not what we send"); // Apple withdraws the permission if nothing is shown
  await expect.poll(async () => (await notifications(page)).map((n) => n.title)).toContain("Change Detector");
});

test("send a test, remove the device, sign out", async ({ page }) => {
  const phone = await Phone.in(page);
  await turnOn(page);
  await page.getByRole("button", { name: "Send test to Chrome on Linux" }).click();
  await expect(alerts(page).getByText("Sent.")).toBeVisible();
  expect(await phone.receives(page)).toMatchObject({ title: "Change Detector", body: "This is a test. Alerts arrive here." });

  await page.getByRole("button", { name: "Remove Chrome on Linux" }).click();
  await expect(alerts(page).getByRole("button", { name: "Turn on for this device" })).toBeVisible();
  await page.reload(); // opening the app doesn't bring it back
  await page.waitForTimeout(1000);
  expect(await (await page.request.get("/api/push/devices")).json()).toEqual([]);

  await alerts(page).getByRole("button", { name: "Turn on for this device" }).click();
  await expect(alerts(page).getByText("Chrome on Linux (this device)")).toBeVisible();
  await page.goto("/settings/account");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/sign-in/);
  // Signing in again on this device brings its alerts back.
  await page.getByLabel("Password", { exact: true }).fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Changes", level: 1 })).toBeVisible();
  await expect.poll(async () => (await (await page.request.get("/api/push/devices")).json()).length).toBe(1);
});

test("a device removed from elsewhere stays away until it's turned on again", async ({ page }) => {
  await Phone.in(page);
  await turnOn(page);
  const [{ id }] = await (await page.request.get("/api/push/devices")).json();
  await page.request.delete(`/api/push/devices/${id}`);
  await page.goto("/");
  await page.waitForTimeout(1000);
  await turnOn(page);
});

test("a subscription that the browser replaces keeps working", async ({ page }) => {
  await Phone.in(page);
  await turnOn(page);
  const devicesNow = async () => (await (await page.request.get("/api/push/devices")).json()) as { id: string; name: string }[];
  const [before] = await devicesNow();
  const replace = async (endpoint: string) => {
    const worker = page.context().serviceWorkers()[0];
    await worker.evaluate(
      ([endpoint, p256dh]) => {
        const event = Object.assign(new Event("pushsubscriptionchange"), {
          newSubscription: { toJSON: () => ({ endpoint, keys: { p256dh, auth: "AAAAAAAAAAAAAAAAAAAAAA" } }) },
          waitUntil: (work: Promise<void>) => work.finally(() => Object.assign(self, { renewed: true })),
        });
        Object.assign(self, { renewed: false }).dispatchEvent(event);
      },
      [endpoint, (await (await page.request.get("/api/push/key")).json()).key], // any key of the right kind
    );
    await expect.poll(() => worker.evaluate(() => (self as unknown as { renewed: boolean }).renewed)).toBe(true);
  };
  await replace("http://testsite:8000/push/new");
  const [after, ...more] = await devicesNow();
  expect(more).toEqual([]);
  expect(after.name).toBe("Chrome on Linux");
  expect(after.id).not.toBe(before.id);
  await replace("http://testsite:8000/push/new"); // the same address with new keys
  expect(await devicesNow()).toHaveLength(1);
});

test("saying no to the browser's question is explained", async ({ page, context }) => {
  await context.clearPermissions();
  await page.addInitScript(() => {
    let answer: NotificationPermission = "default";
    Object.defineProperty(Notification, "permission", { get: () => answer });
    Notification.requestPermission = async () => (answer = "denied");
  });
  await page.goto("/settings/alerts");
  await alerts(page).getByRole("button", { name: "Turn on for this device" }).click();
  await expect(alerts(page).getByText("Notifications are blocked for this site. Allow them in your browser's settings.")).toBeVisible();
});

test("over plain http it explains why, and offers Telegram", async ({ page }) => {
  const errors = watchForErrors(page);
  await page.goto("http://caddy/sign-in?next=%2Fsettings%2Falerts");
  await page.getByLabel("Password", { exact: true }).fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(alerts(page).getByText("Alerts on this device need a secure address (https). Telegram works without one.")).toBeVisible();
  await expect(alerts(page).getByRole("button", { name: "Turn on for this device" })).toHaveCount(0);
  await expect(alerts(page).getByLabel("Bot token")).toBeVisible();
  expect(errors).toEqual([]);
});

test("an iPhone is told to install the app first", async ({ browser, page }) => {
  const { userAgent, viewport, isMobile, hasTouch } = devices["iPhone 15"];
  const iphone = await browser.newContext({ userAgent, viewport, isMobile, hasTouch, storageState: await page.context().storageState() });
  const app = await iphone.newPage();
  await app.goto("http://localhost/settings/alerts");
  await expect(alerts(app).getByText("On an iPhone, first add Change Detector to the Home Screen:")).toBeVisible();
  await expect(alerts(app).getByRole("listitem").filter({ hasText: "Add to Home Screen" })).toBeVisible();
  await checkScreen(app);
  await iphone.close();
});

test("connect Telegram from start to end, and get a change there", async ({ page }) => {
  await page.goto("/settings/alerts");
  await expect(alerts(page).getByText("Telegram can read what the bot sends.")).toBeVisible();
  const token = alerts(page).getByLabel("Bot token");
  await token.fill("123456:not-a-token-that-anybody-has-ever-made");
  await alerts(page).getByRole("button", { name: "Continue" }).click();
  await expect(alerts(page).getByText("Telegram doesn't know this token.")).toBeVisible();
  await token.fill(TOKEN);
  await alerts(page).getByRole("button", { name: "Continue" }).click();

  const link = alerts(page).getByRole("link", { name: "Open @megoo_test_bot" });
  const code = new URL((await link.getAttribute("href"))!).searchParams.get("start");
  await write(`/start ${code}`);
  await expect(alerts(page).getByText("Is this you?")).toBeVisible({ timeout: 15_000 }); // by itself
  await expect(alerts(page).getByText("Sam (@samlee)")).toBeVisible();
  await alerts(page).getByRole("button", { name: "Yes, that's me" }).click();
  await expect(alerts(page).getByText("Connected to @megoo_test_bot")).toBeVisible();
  await expect.poll(async () => (await calls("sendMessage")).at(-1)?.text).toBe("Connected. Alerts from Change Detector will arrive here.");

  const { site, id } = await change(page);
  await expect.poll(async () => (await calls("sendMessage")).length, { timeout: 40_000 }).toBe(2);
  const message = (await calls("sendMessage"))[1];
  expect(message.text).toBe("<b>Order 4821</b>\nDelivery date: 14 January → 2 February");
  expect(message.reply_markup!.inline_keyboard).toEqual([
    [{ text: "Open page", url: site.url }, { text: "Pause", callback_data: `p:${id}` }],
  ]);
  await tap(`p:${id}`);
  await expect.poll(async () => (await readWatch(page, id)).paused, { timeout: 15_000 }).toBe(true);

  await alerts(page).getByRole("button", { name: "Send test" }).click();
  await expect(alerts(page).getByText("Sent.")).toBeVisible();
  await alerts(page).getByRole("button", { name: "Disconnect" }).click();
  await expect(alerts(page).getByLabel("Bot token")).toBeVisible();
});

test("a channel's problem and an undelivered change show up on the home screen", async ({ page }) => {
  const phone = await Phone.in(page);
  await turnOn(page);
  await phone.answers(403);
  await change(page);
  await page.goto("/");
  await expect(page.getByText("App alerts aren't arriving")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("Not delivered")).toHaveCount(1);
  await checkScreen(page);
  await page.getByRole("link", { name: "See the settings" }).click();
  await expect(page).toHaveURL("/settings/alerts");
  await expect(alerts(page).getByText(/The push service refuses alerts/)).toBeVisible();
  await page.getByRole("link", { name: "Back" }).click();
  const entry = page.getByRole("navigation", { name: "Settings" }).getByRole("link", { name: /^Alerts/ });
  await expect(entry).toContainText("Needs you");
  await entry.click();
  await phone.answers(201);
  await page.getByRole("button", { name: "Send test to Chrome on Linux" }).click();
  await expect(alerts(page).getByText(/The push service refuses alerts/)).toHaveCount(0);
  await page.getByRole("link", { name: "Back" }).click();
  await expect(entry).toBeVisible();
  await expect(entry).not.toContainText("Needs you");
  await page.goto("/");
  await page.getByRole("region", { name: "All changes" }).getByRole("link", { name: /14 January/ }).click();
  await expect(page.getByRole("article").getByText("Not delivered")).toBeVisible();
});

test("one watch can be quiet, and so can a whole channel", async ({ page }) => {
  const phone = await Phone.in(page);
  await turnOn(page);
  const site = new WatchedPage();
  await site.shows(order("14 January"));
  const id = await addWatch(page, site);
  await page.goto(`/watches/${id}/edit`);
  await page.getByText("More options").click();
  await expect(page.getByLabel("App alerts")).toHaveValue("");
  await page.getByLabel("App alerts").selectOption("Off");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page).toHaveURL(new RegExp(`/watches/${id}$`));
  expect(await readWatch(page, id)).toMatchObject({ push: false, telegram: null });
  await site.shows(order("2 February"));
  await check(page, id);

  await page.goto("/settings/alerts");
  await alerts(page).getByRole("switch", { name: "Send app alerts" }).uncheck();
  await expect.poll(async () => (await (await page.request.get("/api/account")).json()).push_on).toBe(false);
  await change(page, { name: "Second" });
  await change(page, { name: "Third", push: true }); // its own choice wins
  await phone.receives(page);
  expect((await phone.messages()).map((message) => JSON.parse(message).title)).toEqual(["Third"]);
});

test("the notice can be put away", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Not now" }).click();
  await expect(page.getByText("Alerts are off.")).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", { name: "No changes yet" })).toBeVisible();
  await expect(page.getByText("Alerts are off.")).toHaveCount(0);
});

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme });
    test("Settings are right in every state, at every size", async ({ page }) => {
      test.setTimeout(150_000);
      const errors = watchForErrors(page);
      const everySize = async (state: string, shows: string) => {
        for (const size of Object.values(SIZES)) {
          await test.step(`${state}, ${size.width} px`, async () => {
            await page.setViewportSize(size);
            await page.goto("/settings/alerts");
            await expect(alerts(page).getByText(shows).first()).toBeVisible();
            await checkScreen(page);
          });
        }
      };
      await Phone.in(page);
      await everySize("nothing set up", "@BotFather");
      const { link } = await (await page.request.put("/api/telegram", { data: { token: TOKEN } })).json();
      await everySize("waiting for Start", "tap Start");
      await write(`/start ${new URL(link).searchParams.get("start")}`);
      await expect(alerts(page).getByText("Is this you?")).toBeVisible({ timeout: 15_000 });
      await everySize("asking who it is", "Is this you?");
      await connectTelegram(page);
      await turnOn(page);
      await everySize("both on", "Connected to");
      expect(errors).toEqual([]);
    });
  });
}
