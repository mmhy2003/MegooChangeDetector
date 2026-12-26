import { expect, test } from "@playwright/test";

import { checkScreen, watchForErrors } from "./screens.ts";
import { SIZES } from "../sizes.ts";

for (const [name, viewport] of Object.entries(SIZES)) {
  for (const colorScheme of ["light", "dark"] as const) {
    test(`the setup screen is right at ${name} px, ${colorScheme}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await page.emulateMedia({ colorScheme });
      const errors = watchForErrors(page);
      await page.goto("/setup");
      await checkScreen(page);
      expect(errors).toEqual([]);
    });
  }
}
