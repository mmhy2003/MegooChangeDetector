import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

const CONTROLS = "a[href], button, input, select, textarea, summary";

/** Collects what the browser complains about, such as blocked scripts. Call it before opening a page. */
export function watchForErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}

const LARGE_TEXT = "html { font-size: 200% !important }";

/** As if by the browser's settings. A <style> isn't possible, because the app's own rules forbid it. */
export const restyle = (page: Page, css: string) =>
  page.evaluate((css) => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(css);
    document.adoptedStyleSheets = css ? [sheet] : [];
  }, css);

/** What must be true of every screen, at every size, in light and dark. With `largeText` also at twice the size. */
export async function checkScreen(page: Page, { largeText = false } = {}) {
  if (largeText) {
    await restyle(page, LARGE_TEXT);
    await page.waitForTimeout(200);
    const sideways = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect.soft(sideways, "with large text, scrolls sideways by").toBeLessThanOrEqual(0);
    await restyle(page, "");
  }
  // Not "networkidle": the app keeps a connection open for news.
  await page.waitForLoadState("load");
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  await expect.soft(page.locator("h1:visible")).toHaveCount(1);

  const sideways = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect.soft(sideways, "scrolls sideways by").toBeLessThanOrEqual(0);

  expect.soft(await tooSmall(page), "smaller than 44 px").toEqual([]);

  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect.soft(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" ")}`)).toEqual([]);

  await checkKeyboard(page);
}

function tooSmall(page: Page) {
  return page.locator(CONTROLS).evaluateAll((controls) =>
    controls
      .filter((c) => c.checkVisibility() && c.getBoundingClientRect().width > 1) // "Skip to content" is 1 px until focused
      .filter((c) => !c.closest("p")) // links inside text are as tall as the text
      .map((c) => ({ c, box: (c.closest("label") ?? c).getBoundingClientRect() }))
      .filter(({ box }) => box.width < 44 || box.height < 43.5)
      .map(({ c, box }) => `${c.outerHTML.slice(0, 80)} is ${Math.round(box.width)} × ${Math.round(box.height)}`),
  );
}

async function checkKeyboard(page: Page) {
  // Of a group of radio buttons, Tab only reaches the chosen one.
  const expected = await page.locator(CONTROLS).evaluateAll((controls) => {
    const reachable = controls.filter(
      // tabindex="-1" is for what is reached another way, such as with Enter.
      (c) => c.checkVisibility() && !(c as HTMLInputElement).disabled && !c.matches("[tabindex='-1']") && !(c.matches("[type=radio]") && !(c as HTMLInputElement).checked),
    );
    reachable.forEach((c, i) => c.setAttribute("data-tab-check", String(i)));
    return reachable.length;
  });
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());

  const reached = new Set<string>();
  const unmarked: string[] = [];
  // Some controls have several stops, such as the hours and minutes of a time.
  for (let i = 0; i < expected * 3 + 5 && reached.size < expected; i++) {
    await page.keyboard.press("Tab");
    const now = await page.evaluate(() => {
      const e = document.activeElement;
      if (!e || e === document.body) return null;
      const shown = [e, e.closest("label")].some((x) => {
        const style = x && getComputedStyle(x);
        return style && ((style.outlineStyle !== "none" && style.outlineWidth !== "0px") || style.boxShadow !== "none");
      });
      return { id: e.getAttribute("data-tab-check"), html: e.outerHTML.slice(0, 80), shown };
    });
    if (now?.id == null) continue;
    reached.add(now.id);
    if (!now.shown) unmarked.push(now.html);
  }
  expect.soft(reached.size, "controls the Tab key reaches").toBe(expected);
  expect.soft(unmarked, "focus isn't visible on").toEqual([]);
}
