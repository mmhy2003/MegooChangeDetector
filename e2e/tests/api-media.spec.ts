import { expect, test, type Locator, type Page } from "@playwright/test";

import { bmp, check, readWatch, signUp, WatchedApi, WatchedMedia, wav } from "./testsite.ts";

test.setTimeout(90_000);
test.beforeEach(({ page }) => signUp(page));

const KEY = "sk-SECRET-0123456789";
const RED = bmp(220, 30, 30);
const BLUE = bmp(30, 30, 220);
/** A site that doesn't want its files on others. */
const NOT_ELSEWHERE = JSON.stringify({ "cross-origin-resource-policy": "same-origin" });

const row = (page: Page, name: string | RegExp) => page.getByRole("treeitem", { name });
const card = (page: Page, name: string) => page.getByRole("list", { name: "What you're watching" }).getByRole("listitem").filter({ has: page.locator(`input[value="${name}"]`) });
const isLoaded = (image: Locator) => expect.poll(() => image.evaluate((e: HTMLImageElement) => e.complete && e.naturalWidth)).toBeGreaterThan(0);
const colourOf = (image: Locator) =>
  image.evaluate((e: HTMLImageElement) => {
    const canvas = document.createElement("canvas").getContext("2d")!;
    canvas.drawImage(e, 0, 0);
    const [red, , blue] = canvas.getImageData(e.naturalWidth / 4, e.naturalHeight / 2, 1, 1).data;
    return red > blue ? "red" : "blue";
  });
const changes = async (page: Page, id: string): Promise<string[]> => (await (await page.request.get(`/api/changes?watch=${id}`)).json()).changes.map((change: { description: string }) => change.description);

type Value = { name: string; show_as?: string; rule?: string };
/** Without going through the form. With a key, which mustn't get to the media. */
async function addWatch(page: Page, api: WatchedApi, values: Value[]): Promise<string> {
  const areas = values.map((value) => ({ selector: null, path: [{ name: value.name }], ...value }));
  const request = { headers: [{ name: "X-Key", value: KEY }], params: [{ name: "key", value: KEY }] };
  const answer = await page.request.post("/api/watches", { data: { kind: "api", url: api.url, name: "Profile", areas, request } });
  expect(answer.status(), await answer.text()).toBe(201);
  const { id } = await answer.json();
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 40_000 }).not.toBeNull();
  return id;
}

async function gotNoKey(...all: WatchedMedia[]) {
  for (const media of all) {
    const asked = await media.asked();
    expect(asked.length).toBeGreaterThan(0);
    expect(JSON.stringify(asked)).not.toContain(KEY);
  }
}

test("a picture, from choosing it to a change", async ({ page }) => {
  const [api, media] = [new WatchedApi(), new WatchedMedia()];
  const profile = (sig: number, file = "a.bmp") => ({ json: { followers: 183, avatar: `${media.url}/${file}?sig=${sig}` } });
  await media.is({ type: "image/bmp", headers: NOT_ELSEWHERE }, RED);
  await api.answers(profile(1));
  await page.goto("/watches/new");
  await page.getByRole("radio", { name: "API" }).check();
  await page.getByLabel("Address", { exact: true }).fill(api.url);
  await page.getByRole("button", { name: "Fetch" }).click();
  await row(page, "followers, 183").click();
  await row(page, /^avatar/).press(" ");
  await page.getByRole("button", { name: "Done" }).click();
  await expect(card(page, "followers").getByLabel("Show as")).toHaveCount(0);
  await expect(card(page, "avatar").getByLabel("Show as")).toHaveValue("picture");
  await expect(card(page, "avatar").getByLabel("Tell me when")).toHaveValue("replaced");
  await isLoaded(card(page, "avatar").getByRole("img"));
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page).toHaveURL(/\/watches\/[0-9a-f-]{36}$/);
  const id = page.url().split("/").pop()!;
  const picture = page.getByRole("img", { name: "avatar, as it was last" });
  await expect(picture).toBeVisible({ timeout: 30_000 });
  await isLoaded(picture);
  expect(await colourOf(picture)).toBe("red");
  expect((await picture.boundingBox())!.height).toBeLessThanOrEqual(322);
  await expect(page.getByText("Tells you when it's a different picture")).toBeVisible();
  await page.getByText("Show the address").click();
  await expect(page.getByRole("link", { name: /sig=1/ })).toHaveAttribute("rel", "noopener noreferrer");

  await api.answers(profile(2));
  await check(page, id);
  expect(await changes(page, id)).toEqual([]);
  await media.is({ type: "image/bmp" }, BLUE);
  await api.answers(profile(3));
  await check(page, id);
  expect(await changes(page, id)).toEqual(["avatar is different"]);
  await page.goto("/watches");
  const small = page.getByRole("listitem").filter({ hasText: "testsite" }).getByRole("img");
  await isLoaded(small);
  expect(await colourOf(small)).toBe("blue");
  await page.goto("/");
  await page.getByRole("link", { name: /avatar is different/ }).click();
  await expect(page.getByRole("img", { name: "avatar before the change" })).toBeVisible();
  await expect(page.getByRole("img", { name: "avatar after the change" })).toBeVisible();
});

test("a text that is saved already becomes a picture", async ({ page }) => {
  const [api, media] = [new WatchedApi(), new WatchedMedia()];
  await media.is({ type: "image/bmp" }, RED);
  await api.answers({ json: { avatar: `${media.url}/a.bmp?sig=1` } });
  const id = await addWatch(page, api, [{ name: "avatar" }]);
  await page.goto(`/watches/${id}/edit`);
  await card(page, "avatar").getByLabel("Show as").selectOption("Picture");
  await isLoaded(card(page, "avatar").getByRole("img"));
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page).toHaveURL(`/watches/${id}`);
  await expect(page.getByRole("img", { name: "avatar, as it was last" })).toBeVisible({ timeout: 30_000 });
  expect(await changes(page, id)).toEqual([]);
  expect((await api.asked()).at(-1)!.headers["x-key"]).toBe(KEY);
  await gotNoKey(media);
});

test("a picture that doesn't load", async ({ page }) => {
  const [api, media] = [new WatchedApi(), new WatchedMedia()];
  await media.is({ type: "text/html" }, Buffer.from("<h1>No"));
  await api.answers({ json: { avatar: `${media.url}/a.png` } });
  await page.goto("/watches/new");
  await page.getByRole("radio", { name: "API" }).check();
  await page.getByLabel("Address", { exact: true }).fill(api.url);
  await page.getByRole("button", { name: "Fetch" }).click();
  await row(page, /^avatar/).press(" ");
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText("There's no picture at this address that the app can read.")).toBeVisible();
  await page.getByRole("button", { name: "Start watching" }).click();
  await expect(page.getByText("The picture in “avatar” didn't load")).toBeVisible({ timeout: 40_000 });
  const id = page.url().split("/").pop()!;
  await media.is({ type: "image/png" }, RED);
  await check(page, id);
  const picture = page.getByRole("img", { name: "avatar, as it was last" });
  await expect(picture).toBeVisible();
  await expect(page.getByText("didn't load")).toHaveCount(0);
  await media.is({ status: 403 }, RED); // it has expired
  await check(page, id);
  await expect(page.getByText("The picture in “avatar” didn't load")).toBeVisible();
  await isLoaded(picture);
  expect(await changes(page, id)).toEqual([]);
});

const now = (player: Locator) => player.evaluate((e: HTMLMediaElement) => e.currentTime);

test("a video and a sound play", async ({ page }) => {
  const [api, video, sound] = [new WatchedApi(), new WatchedMedia(), new WatchedMedia()];
  await video.is({ type: "video/webm", headers: NOT_ELSEWHERE });
  await sound.is({ type: "audio/wav" }, wav());
  await api.answers({ json: { clip: `${video.url}/c.webm?sig=1`, tune: `${sound.url}/t.wav` } });
  const id = await addWatch(page, api, [{ name: "clip", show_as: "video", rule: "other_file" }, { name: "tune", show_as: "sound", rule: "other_file" }]);
  await page.goto(`/watches/${id}`);
  expect(await video.asked()).toEqual([]); // nobody wanted to see it yet
  await page.getByRole("button", { name: "Play clip" }).click();
  const clip = page.locator("video");
  await expect(clip).toBeFocused();
  await expect.poll(() => now(clip)).toBeGreaterThan(0.3);
  await clip.evaluate((e: HTMLVideoElement) => { e.pause(); e.currentTime = 1.5; });
  await expect.poll(() => clip.evaluate((e: HTMLVideoElement) => !e.seeking && e.readyState >= 2 && e.currentTime)).toBe(1.5);
  await page.getByRole("button", { name: "Play tune" }).click();
  await expect.poll(() => now(page.locator("audio"))).toBeGreaterThan(0.2);
  await expect(clip).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Play clip" })).toBeVisible();
  await gotNoKey(video, sound);

  await api.answers({ json: { clip: `${video.url}/c.webm?sig=2`, tune: `${sound.url}/t.wav?x` } });
  await check(page, id);
  expect(await changes(page, id)).toEqual([]);
  await api.answers({ json: { clip: `${video.url}/d.webm`, tune: `${sound.url}/t.wav` } });
  await check(page, id);
  expect(await changes(page, id)).toEqual(["clip is another file"]);
  await page.goto("/");
  await page.getByRole("link", { name: /clip is another file/ }).click();
  await expect(page.getByText("c.webm")).toBeVisible();
  await expect(page.getByText("d.webm")).toBeVisible();
  await expect(page.locator("video")).toHaveCount(0);
});

test("a video whose address has expired", async ({ page }) => {
  const [api, old, fresh] = [new WatchedApi(), new WatchedMedia(), new WatchedMedia()];
  await old.is({ type: "video/webm", status: 403 });
  await fresh.is({ type: "video/webm" });
  await api.answers({ json: { clip: `${old.url}/c.webm` } });
  const id = await addWatch(page, api, [{ name: "clip", show_as: "video", rule: "gone" }]);
  await page.goto(`/watches/${id}`);
  await page.getByRole("button", { name: "Play clip" }).click();
  const problem = page.getByRole("alert").filter({ hasText: "This video can't be played. Its address may have expired." });
  await expect(problem).toBeVisible();
  await api.answers({ json: { clip: `${fresh.url}/c.webm` } });
  const before = (await readWatch(page, id)).last_checked_at;
  await page.getByRole("button", { name: "Check now" }).last().click();
  await expect(problem).toHaveCount(0);
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 30_000 }).not.toBe(before);
  await page.getByRole("button", { name: "Play clip" }).click();
  await expect.poll(() => now(page.locator("video"))).toBeGreaterThan(0.2);
});

test("leaving the page ends the video", async ({ page }) => {
  const [api, media] = [new WatchedApi(), new WatchedMedia()];
  await media.is({ type: "video/webm", size: 300_000_000, jumps: false, drip: 0.05 });
  await api.answers({ json: { clip: `${media.url}/c.webm` } });
  const id = await addWatch(page, api, [{ name: "clip", show_as: "video", rule: "other_file" }]);
  await page.goto(`/watches/${id}`);
  await page.getByRole("button", { name: "Play clip" }).click();
  await expect(page.locator("video")).toBeVisible();
  await expect.poll(async () => (await media.asked()).some(({ ended }) => !ended)).toBe(true);
  await page.goto("/logins");
  await expect.poll(async () => (await media.asked()).every(({ ended }) => ended), { timeout: 8_000 }).toBe(true);
});

test("so does a link to another page", async ({ page }) => {
  const [api, media] = [new WatchedApi(), new WatchedMedia()];
  await media.is({ type: "video/webm", size: 300_000_000, jumps: false, drip: 0.05 });
  await api.answers({ json: { clip: `${media.url}/c.webm` } });
  const id = await addWatch(page, api, [{ name: "clip", show_as: "video", rule: "other_file" }]);
  await page.goto(`/watches/${id}`);
  for (let time = 0; time < 5; time++) { // there are four places
    await page.getByRole("button", { name: "Play clip" }).click();
    await expect(page.locator("video")).toBeVisible();
    await expect.poll(async () => (await media.asked()).some(({ ended }) => !ended)).toBe(true);
    await page.getByRole("link", { name: "Watches", exact: true }).first().click();
    await expect(page).toHaveURL("/watches");
    await expect.poll(async () => (await media.asked()).every(({ ended }) => ended), { timeout: 8_000 }).toBe(true);
    await page.goBack();
  }
});

test("a page that says it's a video isn't passed on", async ({ page }) => {
  const [api, media] = [new WatchedApi(), new WatchedMedia()];
  await media.is({ type: "text/html" }, Buffer.from("<script>alert(1)</script>"));
  await api.answers({ json: { clip: `${media.url}/c.mp4` } });
  const id = await addWatch(page, api, [{ name: "clip", show_as: "video", rule: "gone" }]);
  const { areas } = await readWatch(page, id);
  const answer = await page.request.get(`/api/media/${areas[0].id}`);
  expect(answer.status()).toBe(409);
  expect(await answer.text()).not.toContain("script");
});
