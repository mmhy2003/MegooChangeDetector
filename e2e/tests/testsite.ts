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

type ApiStep = { json?: unknown; text?: string; status?: number; headers?: Record<string, string>; delay?: number };

/** One API of the test site. Each test makes its own. */
export class WatchedApi {
  readonly name = randomUUID();
  readonly url = `${SITE}/api-of/${this.name}`;

  /** One answer after another, and the last one again and again. */
  async answers(...steps: ApiStep[]) {
    const response = await fetch(`${SITE}/control/api`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: this.name, steps }),
    });
    expect(response.status).toBe(204);
  }

  async asked(): Promise<{ method: string; headers: Record<string, string>; query: [string, string][]; body: string }[]> {
    return (await fetch(`${SITE}/control/api/${this.name}`)).json();
  }
}

type MediaHow = { type?: string; status?: number; jumps?: boolean; size?: number; drip?: number; stops_after?: number; headers?: string };

/** A picture, a video or a sound of the test site. Without `data` it's a video of 2 seconds. */
export class WatchedMedia {
  readonly name = randomUUID();
  readonly url = `${SITE}/media/${this.name}`;

  async is(how: MediaHow, data?: Buffer) {
    const query = new URLSearchParams(Object.entries(how).map(([name, value]) => [name, String(value)]));
    const response = await fetch(`${SITE}/control/media/${this.name}?${query}`, { method: "PUT", ...(data && { body: new Uint8Array(data) }) });
    expect(response.status).toBe(204);
  }

  async asked(): Promise<{ headers: Record<string, string>; query: string; sent: number; ended: boolean }[]> {
    return (await fetch(`${SITE}/control/media/${this.name}`)).json();
  }
}

/** A picture that anybody can tell from another colour. */
export function bmp(red: number, green: number, blue: number, size = 60): Buffer {
  const row = Math.ceil((size * 3) / 4) * 4;
  const file = Buffer.alloc(54 + row * size);
  file.write("BM");
  file.writeUInt32LE(file.length, 2);
  file.writeUInt32LE(54, 10);
  file.writeUInt32LE(40, 14);
  file.writeInt32LE(size, 18);
  file.writeInt32LE(size, 22);
  file.writeUInt16LE(1, 26);
  file.writeUInt16LE(24, 28);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) file.set(x < size / 2 ? [blue, green, red] : [255, 255, 255], 54 + y * row + x * 3);
  return file;
}

/** A second of a quiet tone. */
export function wav(): Buffer {
  const samples = 8000;
  const file = Buffer.alloc(44 + samples, 128);
  file.write("RIFF"); file.writeUInt32LE(36 + samples, 4); file.write("WAVEfmt ", 8);
  file.writeUInt32LE(16, 16); file.writeUInt16LE(1, 20); file.writeUInt16LE(1, 22);
  file.writeUInt32LE(8000, 24); file.writeUInt32LE(8000, 28); file.writeUInt16LE(1, 32); file.writeUInt16LE(8, 34);
  file.write("data", 36); file.writeUInt32LE(samples, 40);
  for (let i = 0; i < samples; i++) file[44 + i] = 128 + Math.round(10 * Math.sin(i / 3));
  return file;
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

/** The screen for choosing what to watch. */
export const chooser = (page: Page) => page.getByRole("dialog", { name: "Choose what to watch" });

/** What the form says is being watched. */
export const parts = (page: Page) => page.getByRole("list", { name: "What you're watching" }).getByRole("listitem");

/** Loads a page for a new watch, and waits for the chooser. */
export async function openChooser(page: Page, url: string) {
  await page.goto("/watches/new");
  await page.getByLabel("Page", { exact: true }).fill(url);
  await page.getByRole("button", { name: "Load page" }).click();
  await expect(chooser(page)).toBeVisible({ timeout: 40_000 });
}

/** Chooses a part, with the first choice for it. */
export async function pick(page: Page, text: string) {
  await tapOn(page, text);
  await chooser(page).getByRole("button", { name: "Add", exact: true }).click();
}

export async function done(page: Page) {
  await chooser(page).getByRole("button", { name: "Done" }).click();
  await expect(chooser(page)).toHaveCount(0);
}

/** Taps on a text in the picture of the page, or on something with this description. */
export async function tapOn(page: Page, text: string) {
  const picture = page.getByRole("img", { name: "The page" });
  const box = await picture.evaluate((image, wanted) => {
    const elements = JSON.parse(image.closest<HTMLElement>("[data-elements]")!.dataset.elements!);
    return elements.findLast((e: { text: string; label: string }) => (e.text || e.label) === wanted).box;
  }, text);
  const scale = (await picture.boundingBox())!.width / 1280;
  await picture.click({ position: { x: (box[0] + box[2] / 2) * scale, y: (box[1] + box[3] / 2) * scale } });
}

type Settings = { name?: string; areas?: { name: string; selector: string | null; may_disappear?: boolean; rule?: string; wanted?: string }[] } & Record<string, unknown>;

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
  // A part that looks different is looked at for a while, also after the page was loaded once more.
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 90_000 }).not.toBe(before);
}
