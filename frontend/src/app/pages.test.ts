// Next.js doesn't run a layout again when the menu is used, so each page has to check for itself.
import { globSync, readFileSync } from "node:fs";
import { expect, test } from "vitest";

const pages = globSync(["src/app/(app)/**/page.tsx", "src/app/(login-browser)/**/page.tsx"]);

test("there are pages to check", () => expect(pages.length).toBeGreaterThanOrEqual(4));

test.each(pages)("%s checks that you're signed in", (page) => {
  expect(readFileSync(page, "utf8")).toContain("await requireSignedIn();");
});
