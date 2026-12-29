import { writeFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

import { reset, setFoundAt, setupCode, undeliver } from "./database.ts";
import { bmp, check, wav, WatchedApi, WatchedMedia, WatchedPage } from "./testsite.ts";
import { SHOWN, SIGNED_IN, type Shown } from "../sizes.ts";

const LONG = "Donaudampfschifffahrtselektrizitätenhauptbetriebswerkbauunterbeamtengesellschaft";
const ARABIC = "موعد تسليم الطلب رقم ٤٨٢١ من المورد الرئيسي في المدينة";

/** An installation in which every screen has something to show, with names that are hard to fit. */
test("fill the app", async ({ page }) => {
  test.setTimeout(300_000);
  await reset();
  const { request } = page;
  const post = async (path: string, data: object) => {
    const answer = await request.post(path, { data });
    expect(answer.ok(), `${path}: ${await answer.text()}`).toBe(true);
    return answer.json().catch(() => ({}));
  };
  await post("/api/account/setup", { code: setupCode(), password: "correct horse battery", timezone: "Europe/Paris" });
  await request.storageState({ path: SIGNED_IN });
  const longer = await request.patch("/api/account", { data: { time_format: "12h" } });
  expect(longer.ok()).toBe(true);

  const login = await post("/api/logins", { name: LONG, sign_in_url: "http://testsite:8000/cookie/login" });
  const site = new WatchedPage();
  const shows = (date: string) => site.shows(`<title>x</title><p id="a">${date}</p><p id="b">${LONG}</p>`);
  await shows("١٤ يناير");
  const areas = [{ name: ARABIC, selector: "#a" }, { name: LONG, selector: "#b" }];
  const watch = async (name: string, more = {}) => (await post("/api/watches", { url: site.url, name, areas, tags: [LONG.slice(0, 30), "Work"], ...more })).id;
  const [long, arabic] = [await watch(LONG), await watch(ARABIC)];
  await watch("Waits", { login_id: login.id });
  await expect.poll(async () => (await (await request.get(`/api/watches/${arabic}`)).json()).last_checked_at, { timeout: 60_000 }).not.toBeNull();
  await shows("٢ فبراير");
  await check(page, arabic);
  await check(page, long);
  await site.shows("", { status: 404 });
  await check(page, long);
  for (let n = 0; n < 4; n++) await post(`/api/watches/${await watch(`Order ${n}`)}/pause`, {});
  const pictures = new WatchedPage();
  const banner = (colour: string) => `<body style="margin:0"><div id="wide" style="width:900px;height:200px;background:${colour}">Sale</div><div id="tall" style="width:200px;height:2500px;background:${colour}"></div>`;
  await pictures.shows(banner("#def"));
  const part = (name: string, selector: string) => ({ name, selector, exact: true, rule: "looks", wanted: "clearly" });
  const looks = (await post("/api/watches", { url: pictures.url, name: "Banner", areas: [part(LONG, "#wide"), part(ARABIC, "#tall")] })).id;
  await expect.poll(async () => (await (await request.get(`/api/watches/${looks}`)).json()).last_checked_at, { timeout: 60_000 }).not.toBeNull();
  await pictures.shows(banner("#d00"));
  await check(page, looks);
  const lookDifferent = (await (await request.get(`/api/changes?watch=${looks}`)).json()).changes[0].id;
  const media = async (type: string, data?: Buffer) => {
    const one = new WatchedMedia();
    await one.is({ type }, data);
    return `${one.url}/${LONG}`;
  };
  const shop = { [LONG]: ARABIC, orders: [{ id: LONG, state: ARABIC }], picture: await media("image/bmp", bmp(200, 90, 20, 900)), video: await media("video/webm"), sound: await media("audio/wav", wav()), broken: await media("text/html", Buffer.from("x")) };
  const values = [
    { name: LONG, selector: null, path: [{ name: LONG }] },
    { name: ARABIC, selector: null, path: [{ name: "orders" }, { by: "id", is: LONG }, { name: "state" }] },
    { name: LONG, selector: null, path: [{ name: "picture" }], show_as: "picture", rule: "replaced" },
    { name: LONG, selector: null, path: [{ name: "video" }], show_as: "video", rule: "other_file" },
    { name: ARABIC, selector: null, path: [{ name: "sound" }], show_as: "sound", rule: "other_file" },
    { name: ARABIC, selector: null, path: [{ name: "broken" }], show_as: "picture", rule: "replaced" },
  ];
  const source = new WatchedApi();
  await source.answers({ json: shop });
  const asked = { method: "POST", body: LONG, headers: [{ name: LONG.replace("ä", "ae"), value: "x" }], params: [{ name: "key", value: "x" }] };
  const api = (await post("/api/watches", { kind: "api", url: source.url, name: LONG, areas: values, request: asked })).id;
  await expect.poll(async () => (await (await request.get(`/api/watches/${api}`)).json()).last_checked_at, { timeout: 60_000 }).not.toBeNull();
  await source.answers({ json: { ...shop, orders: [], [LONG]: undefined } });
  await check(page, api);
  await setFoundAt(arabic, "2025-12-31T21:42:00Z"); // 10:42 PM
  await undeliver(arabic);
  const { changes } = await (await request.get("/api/changes")).json();
  const ai = { provider: "other", model: LONG.slice(0, 40), address: `http://testsite:8000/${"ai".repeat(20)}`, key: "x", understood: true };
  await post("/api/ai/models", ai);
  writeFileSync(SHOWN, JSON.stringify({ long, arabic, change: changes.find((change: { id: string }) => change.id !== lookDifferent).id, login: login.id, looks, lookDifferent, api } satisfies Shown));
});
