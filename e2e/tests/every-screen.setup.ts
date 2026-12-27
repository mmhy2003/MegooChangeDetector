import { writeFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

import { reset, setupCode } from "./database.ts";
import { check, WatchedPage } from "./testsite.ts";
import { SHOWN, SIGNED_IN, type Shown } from "../sizes.ts";

const LONG = "Donaudampfschifffahrtselektrizitätenhauptbetriebswerkbauunterbeamtengesellschaft";
const ARABIC = "موعد تسليم الطلب رقم ٤٨٢١ من المورد الرئيسي في المدينة";

/** An installation in which every screen has something to show, with names that are hard to fit. */
test("fill the app", async ({ page }) => {
  test.setTimeout(180_000);
  await reset();
  const { request } = page;
  const post = async (path: string, data: object) => {
    const answer = await request.post(path, { data });
    expect(answer.ok(), `${path}: ${await answer.text()}`).toBe(true);
    return answer.json().catch(() => ({}));
  };
  await post("/api/account/setup", { code: setupCode(), password: "correct horse battery", timezone: "Europe/Paris" });
  await request.storageState({ path: SIGNED_IN });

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
  const { changes } = await (await request.get("/api/changes")).json();
  const ai = { provider: "other", model: LONG.slice(0, 40), address: `http://testsite:8000/${"ai".repeat(20)}`, key: "x", understood: true };
  await post("/api/ai/models", ai);
  writeFileSync(SHOWN, JSON.stringify({ long, arabic, change: changes[0].id, login: login.id } satisfies Shown));
});
