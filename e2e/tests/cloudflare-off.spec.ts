import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

import { checkScreen } from "./screens.ts";
import { readWatch, signUp } from "./testsite.ts";

const SITE = "http://testsite:8000";

test("without FlareSolverr, the watch and Settings say how to turn it on", async ({ page }) => {
  test.setTimeout(90_000);
  await signUp(page);
  const name = randomUUID();
  await fetch(`${SITE}/control/challenge`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, mode: "passes" }),
  });
  const data = { url: `${SITE}/gate/${name}/page/${name}`, name: "Order", areas: [{ name: "Date", selector: "#date" }] };
  const { id } = await (await page.request.post("/api/watches", { data })).json();
  await expect.poll(async () => (await readWatch(page, id)).last_checked_at, { timeout: 60_000 }).not.toBeNull();
  await page.goto(`/watches/${id}`);
  await expect(page.getByText("Cloudflare asks for a check")).toBeVisible();
  await expect(page.getByText(/COMPOSE_PROFILES=cloudflare/)).toBeVisible();
  await checkScreen(page);
  await page.goto("/settings/cloudflare");
  await expect(page.getByRole("region", { name: "Cloudflare" })).toContainText("COMPOSE_PROFILES=cloudflare");
  await checkScreen(page);
});
