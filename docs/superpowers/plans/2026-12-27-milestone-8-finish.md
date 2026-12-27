# Milestone 8: Finish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Version 1 is complete: many watches can be handled at once, everything can be backed up and brought back, every screen works for everybody, and there's a list for trying it all out for real.

**Architecture:** One API call does one action for many watches, in one transaction. `make backup` writes one file with the database and the pictures while the app runs. `make restore` builds the restored database next to the current one and only swaps them at the end, so that a failed restore changes nothing.

**Tech Stack:** As in milestone 7. `pg_dump` and `pg_restore` come from the `db` container.

**Spec:** `docs/PRD.md` (sections 4.8, 5, 6, 7 "Commands", 8)

## Global Constraints

- The Global Constraints of the earlier plans still apply.
- **A restore that fails leaves the app as it was,** with its data.
- A backup never contains `.env` or any key from it. `make backup` and `make restore` never print one.
- A backup is private: it holds the texts and pictures of pages behind logins. Its folder is only open to the user (700), its files too (600), and Git ignores it.
- The server needs only Docker, `make`, `bash` and `tar`.
- Every screen: no sideways scrolling, 44 px targets, WCAG AA, usable by keyboard, at 280 to 1280 px, in light and dark.
- No real sites, no local models, and nothing is pushed, unless the product owner says so.

## What the trials showed

Tried on 27 December 2026 with PostgreSQL 18.7 and the app as it is on `develop`.

| Question | Result |
|---|---|
| A backup that is cut off in the middle, restored into a second database | `pg_restore --single-transaction --exit-on-error` stops with an error. The current database isn't touched |
| Swapping the two by renaming | Works in one transaction. It's refused while anybody is connected, so the app has to be stopped, and other connections ended |
| Time | 4 seconds to save 19 MB, 7 to restore it |
| All 12 screens with text twice as large | At 390 px, **Settings scrolls sideways** by 96 px. At 280 px so do Settings (206), Changes (30), a watch (14), a change (10) and New watch (8) |
| With wider letter and line spacing | Settings scrolls sideways by 8 px at 280 |
| A folded phone held sideways (653 × 280) | **"Settings" in the menu is out of sight,** with nothing to show that the menu scrolls |
| An address that doesn't exist | **Next.js's own error page,** without our menu or look |
| Titles of pages | Every watch is called "Watch", every change "Change", every login "Login" |
| Headings on the home screen | From level 1 to level 3, which screen readers announce as a gap |

## Where this differs from the PRD

| PRD | This plan | Why |
|---|---|---|
| Restore brings back data and screenshots | Everybody is signed out after a restore | Otherwise a device that was signed out after the backup would be signed in again |
| Nothing about it | `make restore` first makes a backup of what's there | A wrong file, or a wrong moment, is easy to pick |
| Bulk actions pause, resume, tag, check now, delete | The same, and also taking a tag away | Without it, a tag added to 30 watches by mistake has to be removed 30 times |

## Review Focus

1. **A restore that goes wrong at any step:** a broken or foreign file, no space left, Ctrl+C, a backup from a newer version. The app has its old data and can be started. (Task 2)
2. **Restoring on another server with another `ENCRYPTION_KEY`.** The user hears about it before anything is replaced, and knows what to enter again. (Task 2)
3. **An action for many watches while they're being checked, edited or deleted elsewhere.** No deadlock, no half-done action, and the user hears which watches were left out and why. (Task 1)
4. **Selecting while the list changes by itself or is filtered.** Nothing that isn't on the screen is paused or deleted. (Task 1)
5. **Large text and narrow screens together.** Every button can still be reached. (Task 3)

## File Structure

```
backend/app/watches/many.py                  one action for many watches
frontend/src/app/(app)/watches/watch-list.tsx     the list, and selecting in it
frontend/src/app/(app)/watches/selection-bar.tsx  what can be done with the selected ones
scripts/{backup,restore}.sh                  called by make
scripts/test-backup.sh                       a test group of its own, "backup"
docs/checklist.md                            what to try by hand before relying on it
```

---

### Task 1: Many watches at once

**Files:** `backend/app/watches/{many,routes,schemas}.py`, `frontend/src/app/(app)/watches/{page,watch-list,watch-item,selection-bar}.tsx`, `frontend/src/lib/types.ts`, tests, `e2e/tests/watches.spec.ts`

**Interfaces:**
- Consumes: `service.{pause,resume,check_now,delete}`.
- Produces: `POST /api/watches/many`

```python
class ManyIn(BaseModel):
    ids: list[UUID]                      # 1 to 500, each once
    action: Literal["pause", "resume", "check", "delete", "add_tag", "remove_tag"]
    tag: Tag | None = None               # for the last two: 422 "tag_missing" without it
class ManyOut(BaseModel):
    done: int
    left_out: list[LeftOut]              # name, reason: a sentence for the user
```

**Rules**

- One transaction. The watches are locked in the order of their ids, so that two actions at once can't block each other.
- **Left out, not failed:** a paused watch or one whose login waits, for "check". A watch that doesn't exist any more is left out without a word, because that's what the user sees anyway.
- **"Check now" for many isn't urgent:** whoever is adding a watch at that moment goes first. The minimum of 5 minutes doesn't count, as for one watch.
- Tags compare without case. A tag that's there already isn't added again. Only pausing, resuming and deleting raise `version`: a tag must not throw away a check that's running.
- **Selecting:** a button **Select** in the header, if there are at least 2 watches. Then each watch is a checkbox over its whole card, with the watch's name as its label; the link comes back when selecting ends. **All** selects what's in the list now, and again nothing.
- What leaves the list, because it was deleted or the filter changed, is no longer selected.
- **The bar** is at the bottom, above the tabs on a phone: "3 selected", **Check now**, **Pause**, **Resume**, **Tag**, **Delete**, **Done**. At 280 px it's two rows at most, and the list can be scrolled so far that the bar covers nothing.
- **Tag** opens a dialog with a field that suggests the tags that exist, **Add** and **Remove**. **Delete** asks: "Delete 3 watches and their history?" and lists up to 5 names, then "and 4 more".
- Afterwards: "Paused 3 watches.", and what was left out: "Order 4821 is paused." The message is announced to screen readers. After deleting, selecting ends; otherwise the selection stays.
- Escape ends selecting. Focus goes back to **Select**.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("action", ["pause", "resume", "check", "delete", "add_tag", "remove_tag"])
async def test_does_it_for_all_of_them_and_no_others(action, ...): ...
async def test_what_is_left_out_and_why(...): ...                 # paused, login signed out, gone
async def test_checking_many_does_not_hold_up_a_preview(...): ...  # the next job taken is the preview
async def test_a_tag_is_added_once_in_any_case_and_a_running_check_still_counts(...): ...
async def test_two_actions_for_the_same_watches_at_once(...): ...  # opposite orders, 20 times, no deadlock
async def test_a_check_that_ends_during_the_action(...): ...
async def test_what_is_refused(...): ...                          # none, 501, a tag missing, too long
```

```ts
test("select three, pause them, tag them, delete two")            // at 280 px, by touch
test("a filter and a deleted watch take things out of the selection")
test("everything about selecting works by keyboard")              // Select, Space, Escape, focus
```

Also `checkScreen` with the bar at every size, in light and dark, and with text twice as large.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend frontend e2e_watches`.
- [ ] **Step 3: Implement.** `WatchItem` gets the server's time as a property, because it's now drawn in the browser as well. "Empty" becomes "Empty now", as elsewhere.
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Pause, tag, check and delete many watches at once`.

---

### Task 2: Backup and restore

**Files:** `scripts/{backup,restore,test-backup,test}.sh`, `Makefile`, `.gitignore`, `backend/app/cli.py`, `README.md`, tests

**Interfaces:**
- Produces:
  - `make backup` → `backups/megoo-2026-12-27-1415.tar`; `make restore file=backups/…`
  - The file: `about.json` first, then `database.dump` (`pg_dump -Fc`), then `pictures/<id>.jpg`
  - `about.json`: `{"made_at", "revision" (Alembic's), "key" (a fingerprint), "watches", "changes"}`
  - `python -m app.cli about` prints it. `python -m app.cli can-restore < about.json` answers with a code: 0 yes; 3 made by a newer version; 4 another key; 5 not a backup
  - The fingerprint: `HMAC-SHA256(derive("backup"), "megoo")`, 16 hex digits. It says whether two keys are the same, and nothing else about them

**Backup**

1. The app keeps running. If `db` isn't running, the script starts it, and stops it again afterwards.
2. First the database, then the pictures. So each picture that the database knows is there, apart from those that the daily clean-up removes at that moment.
3. It writes to `….part` and renames at the end. A failure or Ctrl+C leaves no half file.
4. It says the name, the size and: "Keep ENCRYPTION_KEY from .env somewhere else, too. Without it, logins, AI keys and the Telegram token have to be entered again."

**Restore**

1. Check the file: only the three expected kinds of names in the archive, and `can-restore`. A newer backup: "This backup is from a newer version of Megoo. Update first: git pull, make up." Another key: "This backup was made with another ENCRYPTION_KEY. Put that one into .env first. If you've lost it, you can go on, and enter logins, AI keys and the Telegram token again."
2. Say what's in it (date, number of watches and changes) and what will be replaced. Go on only after `yes` was typed. `yes=1` skips the question, for scripts.
3. If there's an account, run a backup first, named `before-restore-…`.
4. Stop `api` and `checker`. From here on, whatever happens, the script starts them again if they were running (`trap`).
5. Restore into `megoo_new` in one transaction, bring it up to date with Alembic, empty `sign_in` and `throttle`, and give back jobs that were taken (`taken_by`, `taken_until`, `tries`).
6. Add the pictures to those that are there. The names are random, and the daily clean-up removes what nobody needs.
7. End other connections, and swap by renaming in one transaction. Drop the old one.
8. Say: "Restored. Sign in again on each device." and, if it was another key, what has to be entered again.

- With another key, secrets that can't be opened must not break anything: a login waits for signing in, Telegram asks for a new token, an AI model says that its key has to be entered again. Push keys are made anew, and each device has to turn alerts on again.
- The README gets a section "Back up", with a line for `cron` and how to move to another server.

- [ ] **Step 1: Write the failing tests** in `scripts/test-backup.sh`, a group of its own with a real installation and data in every table, and in `backend/tests/test_cli.py`

```
a backup, changes afterwards, restore: the data of before, all pictures, everybody signed out
the same on a second, empty installation with the same key: a stored secret can be opened there
with another key: refused without "yes"; afterwards the app starts, and every screen opens
a broken file, a file that isn't a backup, one with ../ in a name, one from a newer version: nothing changed
killed during the restore of the database, and just before the swap: the old data, and the app runs
an older backup is brought up to date
no key and no password from .env is in the file, in the output or in the logs
files 600, folder 700, and no .part file after a failure
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend backup`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again,** and `scripts/test.sh setup`. Expected: all pass.
- [ ] **Step 5: Commit** with the message `Back up everything, and bring it back`.

---

### Task 3: Every screen, for everybody

**Files:** `frontend/src/app/not-found.tsx`, `frontend/src/app/(app)/settings/*`, `components/{app-nav,page-header}.tsx`, the pages whose titles change, `frontend/src/app/pages.test.ts`, `e2e/tests/{every-screen.spec,screens}.ts`; a group `e2e_screens`

**Interfaces:**
- Consumes: `checkScreen(page)`.
- Produces: `checkScreen(page, { largeText?: boolean })`; `e2e/tests/every-screen.spec.ts` with the list `SCREENS`, one entry for each `page.tsx`

**Rules**

- **No screen is forgotten:** a test compares `SCREENS` with all `page.tsx` files, and fails if one is missing.
- Each screen is checked at every size, plus 653 × 280 and 844 × 390, in light and dark, with long names without spaces, and with Arabic ones. At 280 and 390 px also with text twice as large, and with the spacing of WCAG 1.4.12.
- `checkScreen` also uses axe's rules `best-practice` and `wcag22aa`, and checks that every entry of the menu is inside the window.
- **To fix, from the trials:** sideways scrolling with large text and wide spacing; the menu on a low window (below 420 px in height: icons and labels in a tighter column, or beside each other); headings without a gap; a "not found" page of our own for every address, with the menu if signed in, and "Go to Changes".
- **Titles say what's open:** "Order 4821", "Delivery moved from 14 Jan to 2 Feb", "Supplier portal", each followed by "· Megoo".
- **By keyboard:** after a dialog closes, focus is where it was. After something was deleted, it's on the heading of the list.
- **For screen readers:** what appears by itself (looking for it, checking now, saved, an error) is announced once, and not again with each update of the list.
- **Forced colours** (Windows' high contrast): what changed can be told from what didn't, switches show their state, and the focus is visible.
- Motion: with `prefers-reduced-motion`, nothing moves. A test looks for animations that still run.

- [ ] **Step 1: Write the failing tests:** `SCREENS` with the checks above, and

```ts
test("focus comes back after each dialog")
test("news is announced once")                        // three updates of the list, one message
test("changed words can be told apart in forced colours")
test("an address that doesn't exist, signed in and signed out")
```

- [ ] **Step 2: Run them and see them fail** with what the trials found. Run: `scripts/test.sh frontend e2e_screens`.
- [ ] **Step 3: Fix one kind of problem after another.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Look at every screen** at 280 px, at 653 × 280 and at 390 px with large text.
- [ ] **Step 6: Commit** with the message `Make every screen work for everybody`.

---

### Task 4: What the reviews left over

**Files:** `backend/app/ai/{jobs,asking,judging}.py`, `backend/app/alerts/service.py`, `backend/app/jobs/queue.py`, tests

| Left over | Now |
|---|---|
| "Try it", an edit or a delete at the moment a trial ends can block each other. The same for "Find it" | Both lock the model (or the page) first, and then the job |
| "AI isn't working" can stay although it works again | Each answer clears it. Waiting too long for one's turn isn't the model's problem, and isn't written down as one. The change alerts as before |
| AI's sentence is dropped for "3 March" when the page says "03 March", and for "1299" when it says "1 299" | Leading zeros don't count. Digits in groups of three with a space between them, also a narrow one, count as one number and also as several, because nobody can tell which it is |
| A change judged after its area was edited stores the old area's text as what the user was told | Only if the area still has a text |
| A new "Find it" waits for the one before, which is being answered | The one before is stopped when it's replaced, so that its place in line is free. The model itself may still finish its answer |
| A model that changes from local to hosted keeps doing one question at a time | It gets a new line when it changes |

- [ ] **Step 1: Write the failing tests,** one for each row

```python
async def test_trying_and_editing_a_model_at_once(...): ...        # both orders, 20 times, no deadlock
async def test_an_answer_clears_a_problem_that_came_meanwhile(...): ...
async def test_waiting_for_a_turn_is_not_the_models_problem(...): ...
@pytest.mark.parametrize("page, summary", [("03 March", "3 March"), ("09:05", "9:05"), ("1 299 kr", "1299 kr"), ("1\u202f299 kr", "1,299 kr")])
def test_the_same_number_written_another_way(page, summary): ...
def test_numbers_next_to_each_other(): ...                         # "10 200" is 10, 200 and 10200. "5 12" isn't 512
async def test_an_edited_area_is_not_told_the_old_text(...): ...
async def test_a_replaced_question_is_stopped(...): ...
async def test_a_model_that_becomes_hosted_does_two_at_a_time(...): ...
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Finish what the review of milestone 7 left over`.

---

### Task 5: Prove it, and the list for trying it for real

- [ ] **Step 1: Size:** a pretend installation with 200 watches, 20,000 changes and 5,000 pictures. Expected: each list opens in less than a second, selecting all and pausing takes less than 3, a backup less than 2 minutes, a restore less than 5. Write down the numbers.
- [ ] **Step 2: The whole way on an empty folder:** `git clone` from this repository on disk, `make setup`, `make up`, an account, a watch, `make backup`; then a second folder, `make setup`, the key, `make restore`, `make up`. Follow only what the README says, and correct it where that isn't enough.
- [ ] **Step 3: Write `docs/checklist.md`:** what only the product owner can try, because it needs real devices, accounts or sites. Each entry has what is needed, the steps, what should happen, what to look at if it doesn't, and a box to tick. In the order of what matters most:
  1. Signing in to a real site through the login browser on a phone, and that the session holds for a day
  2. **Sign in for me** on that site
  3. App alerts on Android, iPhone and a computer: with the app closed, and after 10 minutes switched off
  4. Telegram: connect, a change, **Pause**, **Not useful**
  5. A real AI model: `make try-ai`, and setting up a watch in under a minute
  6. Two or three sites behind Cloudflare
  7. A backup, and restoring it on another computer
  8. A phone at its largest text, and a screen reader for a few minutes

  Results go into the list without names of sites, because the repository is public.
- [ ] **Step 4: Update** `README.md` (it's no longer "being built": what works, and what nobody has tried for real, with a link to the list), `docs/PRD.md` ("Where this differs", and that milestone 8 is done), and write `docs/findings/milestone-8.md`.
- [ ] **Step 5: Search** the whole repository and its history for real names, addresses, tokens and keys before anybody publishes it. Expected: none, apart from the address of the repository itself.
- [ ] **Step 6: Run `make test` and `make lint`.** Expected: all pass.
- [ ] **Step 7: Commit** with the message `Milestone 8: prove it, and say what's left to try`.

---

## After this plan

Version 1 is complete as far as it can be tested here. What's left is the checklist, and what it finds. "Not in version 1" in the PRD lists what could come after that. Publishing (pushing `develop`, merging it into `main`, a version number) is the product owner's decision.
