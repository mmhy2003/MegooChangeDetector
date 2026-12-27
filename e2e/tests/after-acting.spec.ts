import { expect, test } from "@playwright/test";

import { SIGNED_IN } from "../sizes.ts";

/** Afterwards and one at a time, because they change the lists that every-screen.spec.ts looks at. */
test.describe.configure({ mode: "serial" });
test.use({ storageState: SIGNED_IN });

test("focus is somewhere sensible after deleting", async ({ page }) => {
  const add = async (name: string) =>
    (await (await page.request.post("/api/watches", { data: { url: "http://testsite:8000/", name, areas: [{ name: "A", selector: "h1" }] } })).json()).id;
  await page.goto(`/watches/${await add("Goes away")}`);
  await page.getByRole("button", { name: "Delete" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Delete" })).toBeFocused();
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL("/watches");
  await expect(page.getByRole("heading", { name: "Watches", level: 1 })).toBeFocused();
});

test("news is announced once", async ({ page }) => {
  await page.goto("/watches");
  await page.evaluate(() => {
    const heard: string[] = ((window as unknown as { heard: string[] }).heard = []);
    new MutationObserver((all) => {
      for (const { target } of all) {
        const live = (target instanceof Element ? target : target.parentElement)?.closest("[role=status],[role=alert],[aria-live]");
        if (live?.textContent) heard.push(live.textContent);
      }
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  await page.getByRole("button", { name: "Select" }).click();
  await page.getByRole("checkbox", { name: "Order 0" }).check();
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByText("Resumed 1 watch.")).toBeVisible();
  await page.waitForTimeout(6000); // the watch is checked meanwhile, and the list changes several times
  const heard = await page.evaluate(() => (window as unknown as { heard: string[] }).heard);
  expect(heard.filter((text) => text.includes("Resumed 1 watch."))).toHaveLength(1);
  expect(new Set(heard).size).toBe(1);
});
