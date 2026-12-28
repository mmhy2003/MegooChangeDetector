# Settings in Sections Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Settings shows a list of five sections, beside the open section on wide screens and before it on phones.

**Architecture:** Each section is a page under `/settings/…`. The list is in a layout around them, as on the home screen (`(changes)/layout.tsx` and `changes-pane.tsx`). The layout asks the API what needs the user, and the list shows red dots.

**Tech Stack:** What's there: Next.js 16.5 App Router, Tailwind, Lucide, Vitest with Testing Library, Playwright. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-28-settings-sections-design.md`

## Global Constraints

- Work on the branch `settings-sections`. Nothing is pushed or merged unless the product owner says so.
- Every screen: no sideways scrolling, 44 px targets, WCAG AA, usable by keyboard and screen reader, at 280 to 1280 px, in light and dark, with text twice as large on phones.
- "Wide" starts at 600 px (`sm:`). Only styling changes with the width, so folding never rebuilds the page.
- Red (`attention`) is only for what needs the user.
- The settings themselves, and what the API answers, stay as they are. The backend changes only in one path and in wording.
- Read the guide on layouts in `frontend/node_modules/next/dist/docs/` before writing routes, as `frontend/AGENTS.md` asks.
- Each `page.tsx` starts with `await requireSignedIn();` (`pages.test.ts` looks for it).
- Tests run in containers: `scripts/test.sh <groups>`. Two e2e groups run at a time, as Docker has room for few networks.

**The sections, in order** (address, name, words below it, icon from Lucide):

| Address | Name | Words | Icon |
|---|---|---|---|
| `/settings/general` | General | Appearance, time zone, pictures | `SlidersHorizontal` |
| `/settings/alerts` | Alerts | App alerts, Telegram | `Bell` |
| `/settings/ai` | AI | Models | `Sparkles` |
| `/settings/cloudflare` | Cloudflare | FlareSolverr | `ShieldCheck` |
| `/settings/account` | Account | Password, sign out | `UserRound` |

## Review Focus

1. **A dot that's out of date:** Next.js doesn't run a layout again when moving between its pages, so a dot could contradict the section that's open. (Task 1: the list refreshes when the section changes. Task 2: it goes away after the fix.)
2. **`/settings` at each width:** one `h1` that can be seen, and General isn't announced as open on a phone, where it's hidden. (Tasks 1, 2)
3. **The sign-in ends while a section is open:** signing in leads back to that section. (Task 2)
4. **Signed out between the page and its data:** the API gives null, and the list shows no dots instead of an error. (Task 1)
5. **Folding with half-typed text in a section:** the text, the focus and the section stay. (Task 2)

---

### Task 1: The list

**Files:**
- Create: `frontend/src/lib/settings.ts`, `frontend/src/lib/settings.test.ts`
- Create: `frontend/src/app/(app)/settings/settings-pane.tsx`, `frontend/src/app/(app)/settings/settings-pane.test.tsx`

**Interfaces:**
- Consumes: `AlertChannels`, `CloudflareState` from `@/lib/types`; `PageHeader` with `level`; `cn`.
- Produces:
  - `type SectionName = "general" | "alerts" | "ai" | "cloudflare" | "account"`
  - `SECTIONS: { name: SectionName; label: string; about: string; icon: LucideIcon }[]`, in the order of the table above
  - `needsUser(found: { channels: AlertChannels | null; aiProblems: string[] | null; cloudflare: CloudflareState | null }): SectionName[]`
  - `SettingsPane({ needs, children }: { needs: SectionName[]; children: ReactNode })`, a client component

- [ ] **Step 1: Write the failing tests of `needsUser`**

```ts
import { expect, test } from "vitest";

import { needsUser } from "@/lib/settings";

const fine = { ready: true, on: true, used: true, problem: null };
const broken = { ...fine, problem: "The push service refuses alerts." };
const nothing = { channels: { push: fine, telegram: fine }, aiProblems: [], cloudflare: { state: "ready" } as const };

test("nothing needs the user", () => expect(needsUser(nothing)).toEqual([]));

test.each([
  ["app alerts", { channels: { push: broken, telegram: fine } }, ["alerts"]],
  ["Telegram", { channels: { push: fine, telegram: broken } }, ["alerts"]],
  ["an AI model", { aiProblems: ["The key isn't accepted."] }, ["ai"]],
  ["FlareSolverr", { cloudflare: { state: "not_answering" } as const }, ["cloudflare"]],
])("%s has a problem", (_, found, needs) => expect(needsUser({ ...nothing, ...found })).toEqual(needs));

test("alerts that nobody uses, and FlareSolverr that's off, don't need the user", () => {
  const unused = { push: { ...broken, on: false, used: false }, telegram: fine };
  expect(needsUser({ ...nothing, channels: unused, cloudflare: { state: "off" } })).toEqual([]);
});

test("signed out just now", () => expect(needsUser({ channels: null, aiProblems: null, cloudflare: null })).toEqual([]));
```

- [ ] **Step 2: Write the failing tests of the list**

Mock `next/navigation` as `app-nav.test.tsx` does, with `usePathname` and `useRouter: () => ({ refresh })`. The same `refresh` each time, from `vi.hoisted`.

```tsx
test("the five sections in order", () => {
  show("/settings");
  const links = within(screen.getByRole("navigation", { name: "Settings" })).getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual(
    ["general", "alerts", "ai", "cloudflare", "account"].map((name) => `/settings/${name}`),
  );
  expect(links[1]).toHaveTextContent(/^Alerts.*App alerts, Telegram$/);
});

test("a section that needs the user says so", () => {
  show("/settings", ["ai"]);
  expect(screen.getByRole("link", { name: /^AI/ })).toHaveAccessibleName(/Needs you$/);
  expect(screen.getAllByText("Needs you")).toHaveLength(1);
});

test("the open section is marked, and its title is the page's", () => {
  show("/settings/ai");
  expect(screen.getByRole("link", { name: /^AI/ })).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("heading", { name: "Settings" }).tagName).toBe("H2");
});

test("at /settings nothing is announced as open, as phones only show the list", () => {
  show("/settings");
  expect(screen.getAllByRole("link").filter((link) => link.hasAttribute("aria-current"))).toEqual([]);
  expect(screen.getByRole("heading", { name: "Settings" }).tagName).toBe("H1");
});

test("going to another section asks again what needs the user", () => {
  const { rerender } = show("/settings/ai");
  expect(refresh).not.toHaveBeenCalled();
  path.current = "/settings/alerts";
  rerender(<SettingsPane needs={[]}>content</SettingsPane>);
  expect(refresh).toHaveBeenCalledTimes(1);
});
```

`show(at, needs = [])` sets the path and renders `<SettingsPane needs={needs}>content</SettingsPane>`. Clear `refresh` before each test.

- [ ] **Step 3: Run them and see them fail**

Run: `scripts/test.sh frontend`
Expected: FAILED, `@/lib/settings` and `settings-pane` can't be found.

- [ ] **Step 4: Implement `lib/settings.ts` and `settings-pane.tsx`**

- `needsUser`: alerts if one of the two channels has `problem && used`, AI if there are `aiProblems`, Cloudflare if its state is `not_answering`. In the order of `SECTIONS`.
- The outer element is that of `ChangesPane`, with these columns: `sm:grid-cols-[clamp(12rem,30%,18rem)_minmax(0,1fr)]`. The list is hidden below 600 px when a section is open, and the content when none is, both with `max-sm:hidden`, as there.
- `PageHeader title="Settings"`, `level` 2 when a section is open, else 1.
- `<nav aria-label="Settings">` around a `<ul>`. Below 600 px a card (`rounded-xl border bg-card`, lines between the entries, a `ChevronRight` at the end, entries at least `min-h-16`). From 600 px without the card and the chevron, with rounded entries of at least `min-h-11`.
- Each entry is a `Link` with icon (`aria-hidden`), label, `about` in `text-sm text-muted-foreground`, and if needed a dot (`size-2.5 rounded-full bg-attention`) with `<span className="sr-only">Needs you</span>` in it.
- The open entry looks like that of the main menu (`bg-accent`, label in `font-semibold`). At `/settings` General looks open with `sm:` classes only, and has no `aria-current`.
- An effect on the path calls `router.refresh()` when the path has changed since the first time.

- [ ] **Step 5: Run them and see them pass**

Run: `scripts/test.sh frontend`
Expected: `== frontend: passed`

- [ ] **Step 6: Commit** with the message `Add the list of settings sections`

---

### Task 2: A page for each section

**Files:**
- Create in `frontend/src/app/(app)/settings/`: `layout.tsx`, `section-page.tsx`, `general/page.tsx`, `general/general.tsx`, `alerts/page.tsx`, `ai/page.tsx`, `cloudflare/page.tsx`, `account/page.tsx`
- Move (`git mv`) there: `preference-choice.tsx` to `general/`, `cloudflare.tsx` to `cloudflare/`, `password-form.tsx` and `sign-out.tsx` to `account/`
- Modify there: `page.tsx`, `alerts/alerts.tsx`, `alerts/channel.tsx`, `ai/ai.tsx`, `ai/models.tsx`, `cloudflare/cloudflare.tsx`
- Modify links: `frontend/src/app/(app)/(changes)/layout.tsx:37`, `frontend/src/app/(app)/(changes)/alert-notices.tsx:27,44`, `frontend/src/components/watch-form.tsx:303`, `backend/app/alerts/push.py:78`
- Test: `backend/tests/alerts/test_push.py`, `e2e/tests/{layout,account,alerts,ai,changes,cloudflare,cloudflare-off,every-screen}.spec.ts`

**Interfaces:**
- Consumes: `needsUser`, `SettingsPane` from Task 1.
- Produces: the five addresses; `SectionPage({ title, level, children }: { title: string; level?: 1 | 2; children: ReactNode })`; `General({ level }: { level?: 1 | 2 })`. In each section a `region` with the section's name, which the tests use.

- [ ] **Step 1: Lead the existing tests to the right section**

| Test file | From `/settings` to |
|---|---|
| `alerts.spec.ts` | `/settings/alerts`, also `?next=%2Fsettings%2Falerts`, and `/settings#alerts` in the test of "Turn on". Before "Sign out": `/settings/account` |
| `ai.spec.ts` | `/settings/ai` |
| `cloudflare.spec.ts`, `cloudflare-off.spec.ts` | `/settings/cloudflare` |
| `changes.spec.ts` ("Keep pictures for") | `/settings/general` |
| `account.spec.ts` | Time zone: `/settings/general`, and it leads back there after signing in. Sign out, password and folding: `/settings/account`. The test of the menu keeps `/settings` |
| `every-screen.spec.ts` | Add the five pages to `SCREENS`, and `["/settings/alerts", /^Alerts · Megoo$/]` to the titles. In forced colours, look at Device and Time zone on `/settings/general`, and at Current password and Change password on `/settings/account` |

- [ ] **Step 2: Write the new failing tests**

In `layout.spec.ts`, which runs at all five sizes:

```ts
test("settings: the list, and the section beside it or in its place", async ({ page, viewport }) => {
  const wide = viewport!.width >= 600;
  const list = page.getByRole("navigation", { name: "Settings" });
  await page.goto("/settings");
  await expect(list.getByRole("link")).toHaveCount(5);
  await expect(page.getByLabel("Time zone")).toBeVisible({ visible: wide });
  await list.getByRole("link", { name: /^Alerts/ }).click();
  await expect(page).toHaveURL("/settings/alerts");
  await expect(page.getByRole("heading", { name: "Alerts", level: 1 })).toBeVisible();
  await expect(list).toBeVisible({ visible: wide });
  await page.reload();
  await expect(page.getByRole("heading", { name: "Alerts", level: 1 })).toBeVisible();
  if (!wide) await page.getByRole("link", { name: "Back" }).click();
  else await page.goBack();
  await expect(page).toHaveURL("/settings");
  await expect(list).toBeVisible();
});
```

In `ai.spec.ts`, at the end of "a refused key shows on the home screen, and changes still alert":

```ts
  await page.goto("/");
  await page.getByRole("link", { name: "See the settings" }).click();
  await expect(page).toHaveURL("/settings/ai");
  await page.getByRole("link", { name: "Back" }).click();
  const entry = page.getByRole("navigation", { name: "Settings" }).getByRole("link", { name: /^AI/ });
  await expect(entry).toContainText("Needs you");
  await everySize(page);
  await ai.does(); // the key works again
  await entry.click();
  await page.getByRole("button", { name: "Try it" }).click();
  await expect(page.getByRole("listitem", { name: "Pretender" })).toContainText("Works.", { timeout: 60_000 });
  await page.getByRole("link", { name: "Back" }).click();
  await expect(entry).not.toContainText("Needs you");
```

In `alerts.spec.ts`, in "a channel's problem and an undelivered change show up on the home screen", after "See the settings": the address is `/settings/alerts`. In `account.spec.ts`, at the end of the folding test: the address is still `/settings/account`, and "Change password" can be seen.

In `test_push.py`, in `test_sending_a_test`: `assert phone.messages[0]["path"] == "/settings/alerts"`.

- [ ] **Step 3: Run them and see them fail**

Run: `scripts/test.sh backend e2e`
Expected: both FAILED. In `backend` only the path of the test alert. In `e2e` the pages that don't exist.

- [ ] **Step 4: Build the pages**

- `layout.tsx`: `await requireSignedIn()`, then asks for `/api/alerts/channels`, `/api/ai/problems` and `/api/cloudflare` together, and shows `<SettingsPane needs={needsUser(…)}>`.
- `SectionPage`: `PageHeader` with `back="/settings"` and `backOnlyOnPhones`, then `<section aria-label={title}>` with today's column: `grid max-w-md gap-6 px-4 pb-8 sm:px-6`.
- `General`: Appearance, time zone and pictures, taken from today's `page.tsx`. If there's no account, it leads to `/sign-in?next=%2Fsettings%2Fgeneral`.
- `settings/page.tsx`: titled "Settings", shows `<General level={2} />`, as the list has the `h1` there. `general/page.tsx` shows `<General />`.
- Every other page: its title as `metadata`, `requireSignedIn`, and `SectionPage` around what's there today.
- `Alerts`, `Ai` and `Cloudflare` lose their own `<section>` and `h2`, which the page now has. The titles of cards (`channel.tsx`, `models.tsx`) become `h2`, as they follow the `h1`.
- Links: `/settings/alerts` and `/settings/ai` in the four places. The path of the test alert is `/settings/alerts`.

- [ ] **Step 5: Run every group that uses Settings, in one go**

Run: `scripts/test.sh backend frontend e2e e2e_alerts e2e_ai e2e_changes e2e_watches e2e_cloudflare e2e_screens`
Expected: all nine `passed`.

- [ ] **Step 6: Look at it**

Take screenshots of `/settings` and `/settings/alerts` at 280, 390, 720 and 1280 px, in light and dark, and compare them with the mockup of option 2 that the product owner chose. Look for: the words in the narrow list at 720 px, the dot, the space around the list.

- [ ] **Step 7: Commit** with the message `Show each section of the settings on a page of its own`

---

### Task 3: Words, documents and the complete run

**Files:**
- Modify: `frontend/src/app/(app)/settings/alerts/app-alerts.tsx:27`, `backend/app/alerts/push.py:71`, `backend/app/pages/routes.py:162`, `backend/app/ai/examples.py:256`
- Modify: `docs/PRD.md` (section 5), `docs/checklist.md` (sections 3, 4, 5)

- [ ] **Step 1: Name the section where a text sends the user to Settings**

| Place | New text |
|---|---|
| `app-alerts.tsx` | `Open Megoo from there, and come back to Alerts in Settings.` |
| `push.py` | `No device receives alerts any more. Turn them on again in Settings, under Alerts.` |
| `routes.py` | `There's no AI model that works. Add one in Settings, under AI.` |
| `examples.py` | `There's no AI model that works. Add one in the app, under Settings, AI.` |
| `checklist.md` | "under **Settings**" becomes "under **Settings**, **Alerts**" (twice), and "under **Settings**, at **AI**" becomes "under **Settings**, **AI**" |

- [ ] **Step 2: Add to the PRD, below "Navigation"**

> **Settings** has five sections: General, Alerts, AI, Cloudflare and Account. From 600 px their list is beside the open section, below that it comes first. A red dot marks a section that needs the user.

- [ ] **Step 3: Run everything**

Run in the background: `make lint`, and `scripts/test.sh` with all groups.
Expected: `make lint` ends with 0, and all 20 groups say `passed`. Run a group that failed for lack of room or time again by itself, and say so.

- [ ] **Step 4: Commit** with the message `Say in which section of the settings something is`

## After the last task

One review of the whole branch by a fresh reviewer (model `fable`, only reading, with its own Compose project name), with the spec, this plan and the Review Focus. Then ask the product owner whether to merge into `develop`.
