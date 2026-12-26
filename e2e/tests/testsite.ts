import { randomUUID } from "node:crypto";
import { expect, type Page } from "@playwright/test";

import { reset, setupCode } from "./database.ts";

/** The same page, as these tests and as the app's own browser see it. */
const SITE = "http://testsite:8000";

/** One page of the test site. Each test makes its own. */
export class WatchedPage {
  readonly name = randomUUID();
  readonly url = `${SITE}/page/${this.name}`;

  async shows(html: string, answer: { status?: number; delay?: number } = {}) {
    const response = await fetch(`${SITE}/control/page`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: this.name, html, ...answer }),
    });
    expect(response.status).toBe(204);
  }
}

export const order = (date: string, status = "Confirmed") => `<title>Order 4821</title>
  <body style="margin:0;font:20px sans-serif"><h1>Order 4821</h1>
  <div id="order"><p>Delivery date: <b>${date}</b></p><p><span>Status</span> <b>${status}</b></p></div>`;

export async function signUp(page: Page) {
  await page.addInitScript("window.megooTesting = true"); // see picker.tsx
  await reset();
  const data = { code: setupCode(), password: "correct horse battery", timezone: "Europe/Paris" };
  expect((await page.request.post("/api/account/setup", { data })).status()).toBe(201);
}

/** Taps on a text in the picture of the page. */
export async function tapOn(page: Page, text: string) {
  const picture = page.getByRole("img", { name: "The page" });
  const box = await picture.evaluate((image, wanted) => {
    const elements = JSON.parse(image.closest<HTMLElement>("[data-elements]")!.dataset.elements!);
    return elements.findLast((e: { text: string }) => e.text === wanted).box;
  }, text);
  const scale = (await picture.boundingBox())!.width / 1280;
  await picture.click({ position: { x: (box[0] + box[2] / 2) * scale, y: (box[1] + box[3] / 2) * scale } });
}

type Settings = { name?: string; areas?: { name: string; selector: string | null; may_disappear?: boolean }[] } & Record<string, unknown>;

/** Adds a watch without going through the screen, and waits until it has been read. */
export async function addWatch(page: Page, site: WatchedPage, settings: Settings = {}): Promise<string> {
  const areas = [{ name: "Delivery date", selector: "#order p:nth-of-type(1) b" }];
  const response = await page.request.post("/api/watches", { data: { url: site.url, name: "Order 4821", areas, ...settings } });
  expect(response.status()).toBe(201);
  const { id } = await response.json();
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 40_000 }).not.toBeNull();
  return id;
}

export const readWatch = async (page: Page, id: string) => (await page.request.get(`/api/watches/${id}`)).json();

/** Checks now, and waits until that's done. */
export async function check(page: Page, id: string) {
  const before = (await readWatch(page, id)).last_checked_at;
  await page.request.post(`/api/watches/${id}/check`);
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 40_000 }).not.toBe(before);
}
