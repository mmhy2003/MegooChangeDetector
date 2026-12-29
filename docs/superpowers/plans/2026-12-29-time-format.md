# Time Format Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Under Settings, General, the user chooses between 24 hours and AM/PM, and every time in the app follows.

**Architecture:** The account gets a column `time_format`, read and changed through `/api/account` like the time zone. In the frontend, everything that writes a time takes a `Clock` (time zone and format) instead of the time zone alone, so TypeScript finds each place. `lib/dates.ts` stays the only place that formats.

**Tech Stack:** What's there: FastAPI, SQLAlchemy, Alembic, Next.js 16.5, Vitest, Playwright. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-29-time-format-design.md`

## Global Constraints

- Work on the branch `time-format`. Nothing is pushed or merged unless the product owner says so.
- The label is "Time format", the choices are "24 hours (16:30)" and "AM/PM (4:30 PM)", in this order, between "Time zone" and "Keep pictures for".
- 24 hours is the default, also for accounts that exist. With it, every text stays exactly as it is today.
- AM/PM is "4:30 PM": no zero in front, capital letters. Midnight is "12:00 AM", noon "12:00 PM".
- Every screen: no sideways scrolling, 44 px targets, WCAG AA, at 280 to 1280 px, light and dark, with text twice as large on phones.
- `scripts/test.sh <groups>` runs tests, at most two e2e groups at a time.

## Review Focus

1. **The space before "PM":** Node and browsers write different kinds of it, so the server's text and the browser's could differ, and a line could break there. It's always a non-breaking space. (Task 2)
2. **Just after midnight and at noon:** 00:05 is "12:05 AM" and belongs to the new day, 12:00 is "12:00 PM". (Task 2)
3. **An installation or a backup from before:** it goes on with 24 hours, without an error. (Task 1)
4. **The narrowest screen:** in the list of changes, "10:42 PM" stands next to "Not delivered", the dot and a long name. (Task 2)
5. **Active hours:** "18:00" is a time of day without a date or time zone, and must not be moved by one. (Task 2)

---

### Task 1: The setting

**Files:**
- Create: `backend/migrations/versions/20261229_time_format.py` (revises `4d7e0b1f62a8`)
- Modify: `backend/app/account/{models,routes}.py`
- Test: `backend/tests/test_account.py`

**Interfaces:**
- Produces: `Account.time_format: str`, `"24h"` (default, also `server_default`) or `"12h"`. `GET /api/account` has `time_format`, `PATCH /api/account {"time_format": "12h"}` changes it.

- [ ] **Step 1: Write the tests**

`PREFERENCES` in `test_account.py` gets `"time_format": "24h"`. And, next to the test of `keep_pictures_days`:

```python
r = await client.patch("/api/account", json={"time_format": "12h"})
assert r.json()["time_format"] == "12h"
assert (await client.get("/api/account")).json()["time_format"] == "12h"
for other in ("24", "AM/PM", None):
    assert code_of(await client.patch("/api/account", json={"time_format": other})) == "invalid_input"
```

- [ ] **Step 2: Run them.** `scripts/test.sh backend`. Expected: FAILED, on these only.
- [ ] **Step 3: Implement.** `Literal["24h", "12h"]` in `Preferences` and `PreferencesChange`. The column isn't nullable. `test_health.py` compares the migration with the models.
- [ ] **Step 4: Run them.** `scripts/test.sh backend backup`. Expected: both passed.
- [ ] **Step 5: Commit** "Keep the time format with the account".

---

### Task 2: Times that follow it

**Files:**
- Modify: `frontend/src/lib/{dates,server-api,types,settings}.ts`, `frontend/src/app/(app)/settings/general/general.tsx`, `frontend/src/app/(app)/settings/alerts/{alerts,app-alerts}.tsx`, `frontend/src/components/{login-state,problem-panel}.tsx`, and the pages that use `getTimezone`: `(changes)/{layout,changes-pane}.tsx`, `(changes)/changes/[id]/page.tsx`, `(changes)/changes/ignored/page.tsx`, `watches/{page,watch-list,watch-item}.tsx`, `watches/[id]/page.tsx`, `logins/page.tsx`, `logins/[id]/page.tsx`
- Modify: `docs/PRD.md`
- Test: `frontend/src/lib/dates.test.ts`, `frontend/src/app/(app)/watches/watch-item.test.tsx`, `e2e/tests/{changes.spec,every-screen.setup}.ts`

**Interfaces:**
- Consumes: `time_format` from Task 1.
- Produces, `types.ts`: `Account.time_format: "24h" | "12h"`, `type Clock = Pick<Account, "timezone" | "time_format">`.
- Produces, `dates.ts`: `when(iso, clock: Clock, now?)`, `timeOf(iso, clock: Clock)`, `everyText(watch, clock: Clock)`. `dayOf` keeps taking the time zone, and `forHowLong` doesn't change.
- Produces, `server-api.ts`: `getClock(): Promise<Clock>` instead of `getTimezone`, with `{ timezone: "UTC", time_format: "24h" }` without an account.

- [ ] **Step 1: Write the tests**

In `dates.test.ts`, today's cases with `{ timezone: PARIS, time_format: "24h" }` and the same expected texts. New, with `"12h"` and a non-breaking space (`\u00a0`) before AM and PM:

| Input | Expected |
|---|---|
| `when("2026-06-10T08:42:00Z")` | `at 10:42 AM` |
| `when("2026-06-10T14:30:00Z")` | `at 4:30 PM` |
| `when("2026-06-09T22:05:00Z")` | `at 12:05 AM` (today in Paris) |
| `when("2026-06-10T10:00:00Z")` | `at 12:00 PM` |
| `when("2026-06-01T08:42:00Z")` | `on 1 June at 10:42 AM` |
| `timeOf("2026-06-10T14:30:00Z")` | `4:30 PM` |
| `everyText` with `08:00` to `18:00` | `every hour, from 8:00 AM to 6:00 PM` |
| `everyText` with `00:00` to `12:00`, time zone `Asia/Tokyo` | `every hour, from 12:00 AM to 12:00 PM` |

In `watch-item.test.tsx`: with `"12h"` the card says "Checked at 10:42 AM".

In `changes.spec.ts`, after "times and days follow the account's time zone": **"times follow the time format"**. A watch with active hours 08:00 to 18:00 and one change. In Settings, General, `Time format` has the value `24h` and the two choices; choose `12h`, "Saved" appears, and after a reload it's still chosen. Then `/`, the change, `/watches` and the watch's page each show a time that fits `/\d{1,2}:\d\d\s[AP]M/`, and none that fits `/\b\d\d:\d\d\b(?!\s[AP]M)/`; the watch's page says "from 8:00 AM to 6:00 PM".

`every-screen.setup.ts` sets `time_format: "12h"` right after signing up, because that's the longer one, so all screens are checked with it.

- [ ] **Step 2: Run them.** `scripts/test.sh frontend e2e_changes`. Expected: FAILED, on these only.

- [ ] **Step 3: Implement**

- One function in `dates.ts` writes all times: `Intl` with `en-GB` and two digits for 24 hours, `en-US` with `hour: "numeric"` and `hour12: true` for AM/PM, and every space in it becomes `\u00a0`.
- The hours in `everyText` are read as that time on any day in UTC and written in UTC.
- The prop `timezone` becomes `clock` wherever a time is written. Search for what's left: `grep -rnE "timezone|timeZone" frontend/src --include=*.tsx`. Expected: only the setup form, `general.tsx`, and `dayOf` in `changes-pane.tsx`.
- `general.tsx`: a `PreferenceChoice` with `name="time_format"`. In `settings.ts`, the section's line becomes "Appearance, time, pictures".
- PRD, the line about the account's time zone: next to it, the time format is chosen, 24 hours or AM/PM. The default is 24 hours.

- [ ] **Step 4: Run them.** `scripts/test.sh frontend e2e_changes e2e_screens` and `make lint`. Expected: all passed, exit 0. Look at pictures of Settings, the list of changes and the cards with AM/PM at 280 and 1280 px.
- [ ] **Step 5: Commit** "Write times in the format that was chosen".

## At the end

- [ ] `scripts/test.sh backend frontend backup e2e e2e_changes e2e_watches e2e_watching e2e_api e2e_alerts e2e_logins e2e_screens`: every group that this can touch. Expected: all passed.
