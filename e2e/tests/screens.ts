import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/** What is in front of everything else, if anything is. The rest can't be reached meanwhile. */
const inFront = (page: Page) => page.locator("dialog:modal, body:not(:has(dialog:modal))");

const CONTROLS = "a[href], button, input, select, textarea, summary";

/** Collects what the browser complains about, such as blocked scripts. Call it before opening a page. */
export function watchForErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}

const LARGE_TEXT = "html { font-size: 200% !important }";
// WCAG 1.4.12: nothing may get lost if someone needs more space between letters, words and lines.
const WIDE_TEXT = "* { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important }";

/** As if by the browser's settings. A <style> isn't possible, because the app's own rules forbid it. */
export const restyle = (page: Page, css: string) =>
  page.evaluate((css) => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(css);
    document.adoptedStyleSheets = css ? [sheet] : [];
  }, css);

/**
 * What must be true of every screen, at every size, in light and dark. With `largeText` also at twice the size.
 * `strict` adds rules that go beyond WCAG AA.
 */
export async function checkScreen(page: Page, { largeText = false, strict = false } = {}) {
  if (largeText) {
    for (const [what, css] of [["large", LARGE_TEXT], ["wide", WIDE_TEXT]]) {
      await restyle(page, css);
      await page.waitForTimeout(200);
      expect.soft(await tooWide(page), `with ${what} text, scrolls sideways because of`).toEqual([]);
      expect.soft(await outside(page), `with ${what} text, out of sight in the menu`).toEqual([]);
    }
    await restyle(page, "");
  }
  // Not "networkidle": the app keeps a connection open for news.
  await page.waitForLoadState("load");
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  await expect.soft(inFront(page).locator("h1:visible")).toHaveCount(1);

  const sideways = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect.soft(sideways, `scrolls sideways, because of ${await tooWide(page)}`).toBeLessThanOrEqual(0);

  expect.soft(await tooSmall(page), "smaller than 44 px").toEqual([]);
  expect.soft(await outside(page), "out of sight in the menu").toEqual([]);

  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", ...(strict ? ["wcag22aa", "best-practice"] : [])]).analyze();
  expect.soft(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" ")}`)).toEqual([]);

  await checkKeyboard(page);
}

/** What makes the page wider than the window, if anything does. */
const tooWide = (page: Page) =>
  page.evaluate(() => {
    if (document.documentElement.scrollWidth <= window.innerWidth) return [];
    const all = [...document.body.querySelectorAll("*")];
    const wide = all.filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1);
    // Or a word that reaches out of its box, innermost first.
    const word = all.filter((e) => e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 1 && getComputedStyle(e).overflowX === "visible").reverse();
    return (wide.length ? wide : word).slice(0, 3).map((e) => e.outerHTML.slice(0, 160));
  });

/** Entries of the menu that one can't see, or whose words are cut off or run into each other. */
const outside = (page: Page) =>
  inFront(page).locator("nav[aria-label=Main] a").evaluateAll((links) =>
    links
      .filter((link) => {
        const { left, top, right, bottom } = link.getBoundingClientRect();
        return left < -1 || top < -1 || right > window.innerWidth + 1 || bottom > window.innerHeight + 1 || link.scrollWidth > link.clientWidth + 1;
      })
      .map((link) => link.textContent),
  );

function tooSmall(page: Page) {
  return inFront(page).locator(CONTROLS).evaluateAll((controls) =>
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
  const expected = await inFront(page).locator(CONTROLS).evaluateAll((controls) => {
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
