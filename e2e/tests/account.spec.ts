import { expect, test, type Page } from "@playwright/test";

import { endSignIns, reset, setCloudflare, setupCode } from "./database.ts";

const PASSWORD = "correct horse battery";

test.beforeEach(reset);

async function createAccount(page: Page, at = "/") {
  await page.goto(at);
  await page.getByLabel("Setup code").fill(setupCode());
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Changes", level: 1 })).toBeVisible();
}

/** A page refreshes itself once, when its connection for news is open. Waits for that, too. */
async function openAndSettle(page: Page, address: string) {
  await page.goto("about:blank"); // or a refresh of the page before could be taken for it
  const refreshed = page.waitForResponse((response) => {
    const headers = response.request().headers();
    return headers.rsc === "1" && !headers["next-router-prefetch"];
  });
  await page.goto(address);
  await (await refreshed).finished();
}

async function signIn(page: Page, password = PASSWORD) {
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("a new installation leads to setup, and setup leads home", async ({ page }) => {
  await page.goto("/watches");
  await expect(page).toHaveURL("/setup");
  await createAccount(page);
  await page.goto("/setup");
  await expect(page).toHaveURL("/");
  await page.goto("/sign-in");
  await expect(page).toHaveURL("/");
});

test("a wrong setup code says so and keeps the password typed", async ({ page }) => {
  await page.goto("/setup");
  await page.getByLabel("Setup code").fill("AAAA-AAAA");
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "That setup code isn't right." })).toBeVisible();
  await expect(page.getByLabel("Password", { exact: true })).toHaveValue(PASSWORD);
  await expect(page.getByLabel("Setup code")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByLabel("Setup code")).toHaveAccessibleDescription(/That setup code isn't right\./);
  await expect(page.getByLabel("Password", { exact: true })).not.toHaveAttribute("aria-invalid", "true");
  await page.getByLabel("Setup code").fill(setupCode());
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL("/");
});

test("the time zone comes from the browser", async ({ browser }) => {
  const context = await browser.newContext({ timezoneId: "Asia/Riyadh" });
  const page = await context.newPage();
  await createAccount(page);
  await page.goto("/settings/general");
  await expect(page.getByLabel("Time zone")).toHaveValue("Asia/Riyadh");
  await page.getByLabel("Time zone").selectOption("Europe/Paris");
  await expect(page.getByText("Saved")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Time zone")).toHaveValue("Europe/Paris");
  await context.close();
});

test("signing out and in again", async ({ page }) => {
  await createAccount(page);
  await page.goto("/settings/account");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL("/sign-in");
  await expect(page.getByRole("heading", { name: "Sign in to Change Detector" })).toBeVisible();
  await page.goto("/logins");
  await expect(page).toHaveURL("/sign-in?next=%2Flogins");
  await signIn(page, "not the password");
  await expect(page.getByRole("alert").filter({ hasText: "That password isn't right." })).toBeVisible();
  await signIn(page);
  await expect(page).toHaveURL("/logins");
});

test("the password can be shown and hidden", async ({ page }) => {
  await page.goto("/setup");
  const password = page.getByLabel("Password", { exact: true });
  await password.fill("abc");
  await expect(password).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Show password" }).click();
  await expect(password).toHaveAttribute("type", "text");
  await page.getByRole("button", { name: "Hide password" }).click();
  await expect(password).toHaveAttribute("type", "password");
});

test("after the sign-in ends, the next action leads to sign-in and back", async ({ page }) => {
  await createAccount(page);
  await openAndSettle(page, "/settings/general");
  await endSignIns();
  await page.getByLabel("Time zone").selectOption("Europe/Paris");
  await expect(page).toHaveURL("/sign-in?next=%2Fsettings%2Fgeneral");
  await signIn(page);
  await expect(page).toHaveURL("/settings/general");
});

for (const [place, address] of [["Changes", "/"], ["Watches", "/watches"], ["Logins", "/logins"], ["Settings", "/settings"]]) {
  test(`after the sign-in ends, opening ${place} from the menu leads to sign-in and back`, async ({ page }) => {
    await createAccount(page);
    await openAndSettle(page, address === "/" ? "/logins" : "/");
    await endSignIns();
    await page.getByRole("link", { name: place }).click();
    await expect(page).toHaveURL(`/sign-in?next=${encodeURIComponent(address)}`);
    await signIn(page);
    await expect(page).toHaveURL(address);
  });
}

test("next can't lead to another site", async ({ page }) => {
  await createAccount(page);
  for (const next of ["//evil.example", "/\\evil.example", "https://evil.example", "/.//evil.example/x", "/a/..//evil.example"]) {
    await endSignIns();
    await page.goto(`/sign-in?next=${encodeURIComponent(next)}`);
    await signIn(page);
    await expect(page).toHaveURL("http://localhost/");
  }
});

test("works over plain http from another device", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  await createAccount(page, "http://caddy/");
  await page.goto("http://caddy/settings/account");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL("http://caddy/sign-in");
  await signIn(page);
  await expect(page).toHaveURL("http://caddy/");
  expect(problems).toEqual([]);
});

test("changing the password signs out the other browser", async ({ page, browser }) => {
  await createAccount(page);
  const other = await (await browser.newContext()).newPage();
  await other.goto("/");
  await signIn(other);
  await expect(other).toHaveURL("/");

  await page.goto("/settings/account");
  await page.getByLabel("Current password").fill(PASSWORD);
  await page.getByLabel("New password").fill("a brand new password");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Password changed. Your other devices are signed out.")).toBeVisible();
  await expect(page.getByLabel("Current password")).toHaveValue("");

  await other.reload();
  await expect(other).toHaveURL("/sign-in?next=%2F");
  await signIn(other, "a brand new password");
  await expect(other).toHaveURL("/");
  await other.context().close();
});

test("opening the app keeps you signed in for longer", async ({ page, context }) => {
  await createAccount(page);
  const daysLeft = async () => {
    const cookie = (await context.cookies()).find((c) => c.name === "megoo_session")!;
    return (cookie.expires * 1000 - Date.now()) / 86_400_000;
  };
  const [cookie] = await context.cookies();
  await context.addCookies([{ ...cookie, expires: Date.now() / 1000 + 86_400 }]);
  expect(await daysLeft()).toBeLessThan(2);
  await page.goto("/");
  await expect.poll(daysLeft).toBeGreaterThan(89);
});

test("folding keeps what was typed", async ({ page }) => {
  await createAccount(page);
  await page.setViewportSize({ width: 720, height: 800 });
  await page.goto("/settings/account");
  await page.getByLabel("Current password").fill("half a pass");
  await page.setViewportSize({ width: 280, height: 653 });
  await expect(page.getByLabel("Current password")).toHaveValue("half a pass");
  await expect(page.getByLabel("Current password")).toBeFocused();
  await expect(page).toHaveURL("/settings/account");
  await expect(page.getByRole("button", { name: "Change password" })).toBeVisible();
});

test("a setting that was just changed is still right after going back", async ({ page }) => {
  await createAccount(page);
  await page.setViewportSize({ width: 720, height: 800 });
  await page.goto("/settings/general");
  await page.getByLabel("Time zone").selectOption("Asia/Riyadh");
  await expect(page.getByText("Saved")).toBeVisible();
  await page.getByRole("link", { name: /^Alerts/ }).click();
  await expect(page.getByRole("heading", { name: "Alerts", level: 1 })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "General", level: 1 })).toBeVisible();
  await expect(page.getByLabel("Time zone")).toHaveValue("Asia/Riyadh");
});

test("the dot at Cloudflare goes away in the list that stays beside the sections", async ({ page }) => {
  await createAccount(page);
  await page.setViewportSize({ width: 720, height: 800 });
  const entry = page.getByRole("link", { name: /^Cloudflare/ });
  await expect(async () => {
    await setCloudflare("not_answering"); // again if the checker has just written its own
    await page.goto("/settings/cloudflare");
    await expect(entry).toContainText("Needs you", { timeout: 1000 });
  }).toPass();
  await setCloudflare("ready");
  await page.getByRole("link", { name: /^General/ }).click();
  await expect(page.getByRole("heading", { name: "General", level: 1 })).toBeVisible();
  await expect(entry).not.toContainText("Needs you");
});
