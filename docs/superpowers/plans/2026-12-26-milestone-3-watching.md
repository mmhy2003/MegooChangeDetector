# Milestone 3: Watching Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The user picks parts of a web page by hand, the app checks them on a schedule, and every change appears on the home screen with the text and a picture from before and after.

**Architecture:** A `checker` container runs the backend's code and takes jobs from a table in PostgreSQL. It loads pages in a separate `browser` container that can reach the internet and the home network, but not the database or the API. The API never loads pages itself: it writes a job, and tells open screens when something is new.

**Tech Stack:** As in milestone 2, plus Playwright 1.66.1 (Python) and `mcr.microsoft.com/playwright:v1.66.1-noble`.

**Spec:** `docs/PRD.md` (sections 4.3, 4.4, 4.7, 4.8, 5, 6 and 7), `docs/design/screens.html`

## Global Constraints

- Everything in the milestone 2 plan's Global Constraints still applies: sizes, 44 px, contrast, wording, error format, one account, nothing secret in logs.
- A problem is never recorded as a change, and never replaces the last good text.
- The default schedule is every hour. The minimum is 5 minutes.
- At most 2 pages are open at once, and one check takes at most 90 seconds.
- Two checkers must never do the same job. A job whose checker stops is picked up again.
- Only the checker talks to the browser. The browser can't reach the database, the API or the frontend.
- The browser's control address contains a secret. A page being watched can otherwise take over the browser: in a trial, a web page connected to `ws://127.0.0.1:3000`.
- Text is compared after normalising: Unicode NFC, every run of spaces (including non-breaking ones) counts as one space, and empty lines are dropped.
- Left out on purpose: logins (milestone 5), FlareSolverr (6), AI and "Tell me when" (7), alerts (4), bulk actions (8). No buttons for them.

## Review Focus

1. **The page is still loading when it's read**, and shows "Loading…" or a grey placeholder. The recorded text is the finished one. (Task 3)
2. **The site adds a banner above the area.** The area is still found, and nothing else is taken for it. (Task 3)
3. **The user edits, pauses or deletes a watch while it's being checked.** No change, error or new job appears for the old version. (Task 4)
4. **Active hours run past midnight, or the clocks change.** The next check is at the right moment. (Task 2)
5. **The page is enormous:** a million characters or 50,000 px tall. The check finishes, and the app says what it left out. (Task 3)

## File Structure

```
backend/app/
  checker.py                 the checker's main loop
  watches/  models.py  schemas.py  service.py  routes.py  schedule.py
  jobs/     models.py  queue.py
  pages/    browser.py       connecting, one shared browser
            loading.py       open a page, wait until it's ready
            reading.py       read areas, normalise, take pictures
            elements.py      what can be picked on a page
            preview.py  models.py  routes.py
  checks/   decide.py        pure: what do these readings mean?
            run.py           one check from start to end
            problems.py      codes and wording
  changes/  models.py  service.py  routes.py  describe.py  difference.py
  pictures/ models.py  store.py  routes.py
  events.py                  live updates
browser/Dockerfile
frontend/src/app/(app)/(changes)/  layout.tsx  page.tsx  changes/[id]/page.tsx
frontend/src/app/(app)/watches/    page.tsx  new/  [id]/  [id]/edit/
frontend/src/components/           picker/  watch-form.tsx  difference.tsx  live-updates.tsx  picture.tsx
testsite/testsite/app.py           /page/{name} and /control/page
```

---

### Task 1: Close the open points from milestone 2

The app is about to hold private page content, so this comes first.

**Files:** `caddy/Caddyfile`, `compose.yaml`, `scripts/setup.sh`, `backend/app/account/*`, `backend/app/cli.py`, `frontend/src/proxy.ts`, `frontend/src/components/form.tsx`, and their tests

- [ ] **Step 1: Write the failing tests**

| Test | Expected |
|---|---|
| `test_status_while_signing_out_elsewhere` (backend): 50 status calls at the same time as a sign-out | Only 200 answers |
| `test_long_password_with_accents_matches_in_both_encodings`: 900 letters `é`, typed as one and as two characters | 204 both times |
| `test_reset_password_ends_the_wait`: 6 wrong tries, reset, then sign in with the new password | 204 |
| e2e `a huge request is refused`: 2 MB to `/api/account/sign-in` | 413 |
| e2e `the page may only run its own scripts`: the `Content-Security-Policy` header, and no console errors on any screen | As below |
| `return address with a dot` (vitest, on the proxy's matcher): `/watches/example.com` | Is handled |
| Setup screen: a wrong code marks its field with `aria-invalid` and links it to the message | Yes |

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend frontend e2e`.
- [ ] **Step 3: Implement**
  - Renew a sign-in with one `UPDATE … WHERE token_hash = …`. No row means signed out.
  - Measure password length after normalising.
  - Move the throttle to the database (table `throttle`, one row per address), so that `reset-password` can clear it and a restart doesn't forget it.
  - Caddy: at most 1 MB per request to `/api/*`, and `Strict-Transport-Security: max-age=31536000` on https only.
  - Policy, with a fresh nonce per request, set in `proxy.ts`: `default-src 'self'; script-src 'self' 'nonce-…' 'strict-dynamic'; style-src 'self' 'nonce-…'; img-src 'self' blob: data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`. Do not add `upgrade-insecure-requests`: it breaks the app over plain http. Give `next-themes` the nonce.
  - All services: `security_opt: [no-new-privileges:true]` and `cap_drop: [ALL]`, adding back only what Caddy (`NET_BIND_SERVICE`) and PostgreSQL's first start need.
  - `setup.sh` writes a new file and moves it into place. It also creates `BROWSER_KEY`, used in task 3.
- [ ] **Step 4: Run `make test` and `make lint`.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Close the open points from milestone 2`.

---

### Task 2: Watches, schedule and jobs

**Files:** `backend/app/watches/*`, `backend/app/jobs/*`, one migration, `backend/tests/watches/`, `backend/tests/test_queue.py`

**Interfaces:**
- Produces:
  - `Watch`: `id: UUID`, `name`, `url`, `tags: list[str]`, `paused: bool`, `every_minutes: int`, `active_from: time | None`, `active_to: time | None`, `active_days: list[int]` (0 is Monday, empty means every day), `loading: "automatic" | "quick" | "browser"`, `loads_quickly: bool | None`, `version: int`, `last_checked_at`, `picture_id`, `problem: str | None`, `problem_since`, `problem_detail`, `failures: int`
  - `Area`: `id: UUID`, `watch_id`, `position: int`, `name`, `selector: str | None` (None is the whole page), `may_disappear: bool`, `text: str | None` (None until first read)
  - `next_check(now: datetime, watch: Watch, timezone: str) -> datetime` in `schedule.py`
  - `Job`: `id`, `kind: "check" | "preview" | "clean_up"`, `subject: UUID | None`, `run_at`, `taken_until`, `taken_by: UUID | None`, `tries: int`
  - In `queue.py`: `take(db, now, worker: UUID) -> Job | None`, `keep(db, job, now) -> bool`, `finish(db, job) -> bool`, `put_back(db, job, run_at) -> bool`. The last three return False when the job is no longer this worker's

| Route | Does |
|---|---|
| `GET /api/watches?search=&tag=&state=` | List with areas, current text and problem. `state` is `active`, `paused` or `problem` |
| `POST /api/watches`, `GET`, `PATCH`, `DELETE /api/watches/{id}` | Create, read, edit, delete |
| `POST /api/watches/{id}/check`, `/pause`, `/resume`, `/duplicate` | |
| `GET /api/tags` | All tags in use |

**Rules**

- The jobs table is the schedule. An active watch always has exactly one unfinished `check` job (a partial unique index makes sure), and a paused one has none. "Check now" sets `run_at` to now. Creating, resuming or editing also checks now.
- `take` uses `FOR UPDATE SKIP LOCKED` and holds the job for 2 minutes. `keep` extends that. A job tried 3 times without finishing counts as a page error (task 4) and goes back on schedule.
- After downtime a watch is checked once, because it has one job.
- `next_check` adds the interval, and if that falls outside the active hours or days, moves it to the start of the next active period. Hours may run past midnight; such a period belongs to the day it starts on. Work in the account's time zone, so that 08:00 stays 08:00 when the clocks change.
- Every edit raises `version`. An area whose selector changed, or that is new, starts again without a text.
- Addresses must be `http` or `https` and at most 2,000 characters. An address without either gets `https://`. A watch has 1 to 20 areas, and names of at most 100 characters.
- A tag is trimmed, at most 30 characters, and compared without regard to case.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("now, every, hours, days, expected", [
    ("2026-06-01 10:00", 60, None, [], "2026-06-01 11:00"),
    ("2026-06-01 17:30", 60, ("08:00", "18:00"), [], "2026-06-02 08:00"),
    ("2026-06-01 23:30", 60, ("22:00", "06:00"), [], "2026-06-02 00:30"),       # past midnight
    ("2026-06-05 23:30", 60, ("22:00", "06:00"), [4], "2026-06-06 00:30"),      # Friday's period goes on
    ("2026-06-06 05:30", 60, ("22:00", "06:00"), [4], "2026-06-12 22:00"),      # and then waits a week
    ("2026-06-05 17:30", 60, ("08:00", "18:00"), [0, 1, 2, 3, 4], "2026-06-08 08:00"),
    ("2026-03-28 17:30", 60, ("08:00", "18:00"), [], "2026-03-29 08:00"),       # clocks change that night
    ("2026-10-24 17:30", 60, ("08:00", "18:00"), [], "2026-10-25 08:00"),
])
def test_next_check(now, every, hours, days, expected): ...   # local times in Europe/Paris

async def test_two_workers_never_get_the_same_job(db): ...    # 20 jobs, 5 workers at once, 20 different jobs
async def test_a_job_is_taken_again_after_its_worker_stops(db, clock): ...
async def test_a_worker_that_was_too_slow_cannot_finish(db, clock): ...      # finish() is False, the new worker's is True
async def test_active_watches_have_one_job_and_paused_ones_none(client, db): ...   # create, edit, pause, resume, check, duplicate, delete
async def test_after_downtime_a_watch_is_checked_once(client, db, clock): ...
async def test_search_by_name_address_and_tag(client): ...
async def test_editing_an_area_starts_it_again(client, db): ...              # its text is None, the others keep theirs
@pytest.mark.parametrize("url", ["ftp://x.com", "javascript:alert(1)", "file:///etc/passwd", "http://", "x" * 2001])
async def test_unusable_addresses_are_refused(client, url): ...              # 422 unusable_address
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass, and the milestone 2 test that every route needs sign-in covers the new ones by itself.
- [ ] **Step 5: Commit** with the message `Add watches, their schedule and the job queue`.

---

### Task 3: Loading and reading pages

**Files:** `browser/Dockerfile`, `backend/app/pages/{browser,loading,reading,elements}.py`, `backend/app/pictures/*`, `testsite/testsite/app.py`, `backend/tests/pages/`; `browser`, `testsite` and `page-tests` in `compose.test.yaml`; a `pages` group in `scripts/test.sh`

**Interfaces:**
- Consumes: `Area` from task 2.
- Produces:

```python
class PageError(Exception): code: str; detail: str          # codes in the table below
@dataclass(frozen=True)
class Reading: text: str | None; box: tuple[int, int, int, int] | None   # None: not on the page. "" : there, but empty
@dataclass(frozen=True)
class Snapshot: readings: list[Reading]; title: str; picture: bytes | None; picture_top: int; shortened: bool

async def open_browser() -> Browser                          # connects again if the connection was lost
@asynccontextmanager
async def open_page(browser, url: str, quickly: bool) -> AsyncIterator[Page]    # raises PageError
async def read(page, selectors: list[str | None], picture: bool) -> Snapshot
def normal(text: str) -> str
async def pickable(page) -> list[Element]    # Element: selector, box, parent: int | None, text (first 200 characters)
```

- Test site: `POST /control/page {"name", "html", "status", "delay", "headers"}` sets what `GET /page/{name}` answers, and `GET /control/state` also counts the visits to each.

| Code | When |
|---|---|
| `no_answer` | The address doesn't exist, refuses the connection, or has a certificate problem |
| `too_slow` | No usable page within 45 seconds |
| `refused` | Status 401, 403 or 429 |
| `not_there` | Status 404 or 410 |
| `site_error` | Any other status of 400 or above |
| `cloudflare` | The header `cf-mitigated: challenge` |
| `not_a_page` | A download, a PDF, or anything else that isn't text or HTML |
| `browser_stopped` | The app's own browser went away |

**Rules**

- **Browser container:** Playwright 1.66.1 built into the image, running as `pwuser` with `run-server --path /$BROWSER_KEY`, `init: true`, `shm_size: 1gb`, `mem_limit: 2gb`. It joins only the new network `pages`, together with the checker. The checker is also on `data`, and listens on no port.
- **Identity:** the browser's own user agent, with `HeadlessChrome/161.0.8219.4` replaced by `Chrome/161.0.0.0`, taken from `browser.version`. Milestone 5 replaces this with FlareSolverr's.
- **Quickly:** the same browser with scripts switched off and every request except the page itself refused. The same code then reads the text, so both ways can't disagree about spacing. In a trial this took 0.13 seconds.
- **Ready:** wait for `domcontentloaded`, then until the watched texts exist and haven't changed for 1 second. After 15 seconds, take what's there. Loading quickly needs no waiting.
- **Text:** `innerText`, normalised, and shortened to 200,000 characters. The whole page is `document.body`.
- **Selectors:** CSS, or XPath if it starts with `/` or `(`. If several elements match, use the first visible one.
- **Picked selectors:** the shortest one that matches only that element, from: an `id`; a `data-testid`, `data-id` or `itemprop`; otherwise a path of tag names with `:nth-of-type`, starting from the nearest ancestor that has one of those. Skip `id`s that contain four or more digits in a row or look like `:r1:`, because sites generate those anew. Never use class names from styling tools.
- **Pictures:** JPEG, 1,280 px wide, from 200 px above the first area found to 200 px below the last, and at most 4,000 px tall. For the whole page, the top 4,000 px.
- **Pictures on disk:** `pictures/store.py` keeps them on the volume `pictures`, one file per row in the table `picture` (`id`, `width`, `height`, `boxes` per area, `taken_at`). `GET /api/pictures/{id}` serves them only when signed in, with `Cache-Control: private, no-store`.

- [ ] **Step 1: Write the failing tests** against the real browser and the test site

```python
async def test_reads_text_as_people_see_it(load): ...
    # <div>Price</div><div>10&nbsp;EUR</div><p hidden>no</p>  ->  "Price\n10 EUR"
async def test_waits_for_the_finished_text(load): ...           # "Loading…" becomes "14 January" after 2 s
async def test_a_clock_on_the_page_does_not_block_reading(load): ...   # text changes every 100 ms: read after 15 s
async def test_quickly_and_fully_read_the_same(load): ...       # same HTML both ways, same text
async def test_quickly_runs_no_scripts_and_loads_nothing_else(load, site): ...
async def test_missing_and_empty_are_different(load): ...       # None and ""
async def test_a_banner_above_does_not_move_the_area(load): ... # pick, insert <div> before, read: same text
async def test_picked_selectors_find_exactly_their_element(load): ...  # every element of a 300-element page
async def test_generated_ids_are_not_used(load): ...            # id="ember12345", id=":r1:"
async def test_enormous_pages_finish(load): ...                 # 1,000,000 characters, 50,000 px: < 45 s, shortened, 4,000 px
@pytest.mark.parametrize("answer, code", [
    (dict(status=404), "not_there"), (dict(status=503), "site_error"), (dict(status=403), "refused"),
    (dict(status=403, headers={"cf-mitigated": "challenge"}), "cloudflare"),
    (dict(headers={"content-type": "application/pdf"}), "not_a_page"), (dict(delay=60), "too_slow"),
])
async def test_page_errors(load, answer, code): ...
async def test_unknown_host_is_no_answer(load): ...
async def test_browser_comes_back_after_stopping(load): ...
async def test_pages_cannot_control_the_browser(load): ...      # a page's WebSocket to 127.0.0.1:3000 never opens
async def test_the_browser_cannot_reach_the_app(load): ...      # http://api:8000 and db:5432: no_answer
async def test_pictures_need_sign_in(client, other_client): ...
```

Make the 45-second limit a parameter, so that the `too_slow` test uses 3 seconds.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh pages`.
- [ ] **Step 3: Implement.** Write the page scripts (`pickable`, reading) as `.js` files next to the Python, so that they can be linted.
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Load pages in a separate browser, and read parts of them`.

---

### Task 4: The checker

**Files:** `backend/app/checker.py`, `backend/app/checks/*`, `backend/app/changes/models.py`, `backend/app/pages/{preview,models,routes}.py`, one migration, `checker` in `compose.yaml`, `backend/tests/checks/`

**Interfaces:**
- Consumes: the queue and `next_check` (task 2); `open_page`, `read`, `pickable` (task 3).
- Produces:
  - `decide(areas: list[AreaBefore], readings: list[Reading]) -> Decision` with `changed: list[ChangedArea]`, `missing: list[UUID]`, `new_texts: dict[UUID, str]`, `look_again: bool`. No database, no browser
  - `Change`: `id: UUID`, `watch_id`, `found_at`, `read_at: datetime | None`, `before_picture_id`, `after_picture_id`; `ChangedText`: `change_id`, `area_id: UUID | None`, `name`, `before`, `after`
  - `POST /api/previews {"url"}` gives 202 `{"id"}`; `GET /api/previews/{id}` gives `{"state": "working" | "ready" | "failed", "message", "title", "picture_id", "width", "height", "shortened", "elements"}`

**One check**

1. Load the page the way this watch does. An `automatic` watch that has never been read is loaded both ways, and loads quickly from then on if every area has the same text.
2. A `PageError` is a problem with that code. If the page was loaded quickly and the code is `refused` or `cloudflare`, load it in the browser first, and use the browser from then on if that works.
3. For each area, compare with its stored text:

| Stored | Now | Result |
|---|---|---|
| None (never read) | Any text, or empty | Store it. Not a change |
| Any | Not on the page | Look again. Still missing: a problem, `area_missing`; if it may disappear, treat it as empty |
| Some text | Empty | Look again. Still empty: a change |
| Same after normalising | | Nothing |
| Different | | A change |

4. "Look again" loads the page once more. A watch that loads quickly is loaded in the browser that time, and if that finds the area, it uses the browser from then on.
5. All changed areas of one check are one change. A missing area doesn't stop the others from being compared and saved.
6. Before saving, lock the watch and compare `version`. If it was edited, paused or deleted meanwhile, save nothing. If `finish` returns False, save nothing.
7. Save the change, texts, pictures, problem and next job in one transaction.

**Pictures:** a watch that uses the browser gets a new picture at each good check, and the previous one becomes "before" when there's a change. A quick watch gets one at its first check, and then only when it changes.

**Problems**

- A problem has a code, `problem_since` and `failures`. A good check clears all three. A different code starts them again.
- `problems.py` holds the wording. Title and what to do next, for example: `not_there`: "The page is gone" / "The site says this address no longer exists. Open the page to see where it moved, then edit the watch." `area_missing`: "Can't find “Delivery date”" / "The page has changed. Pick the area again."

**The process**

- Two jobs at a time, each limited to 90 seconds. It holds its job with `keep` every 30 seconds.
- When asked to stop, it takes no new jobs, gives the current ones 20 seconds, then puts them back.
- `clean_up` runs once a day: it removes pictures of changes older than the account's `keep_pictures_days` (default 90, a new column that `PATCH /api/account` accepts: 30, 90 or 365), previews older than a day, and pictures that nothing refers to.
- Health check: a file touched on every round of the loop, at most 60 seconds old.

- [ ] **Step 1: Write the failing tests**

`decide`: one test per row of the table, plus: two areas where one is missing and one changed; only spacing changed; Arabic text; `may_disappear` in both directions.

```python
async def test_first_check_stores_texts_without_a_change(watch, check): ...
async def test_a_change_is_saved_with_both_pictures(watch, check, site): ...
async def test_a_problem_is_not_a_change(watch, check, site): ...           # 503, then the old text again: no change, problem cleared
async def test_a_page_that_is_briefly_empty_is_not_a_change(watch, check, site): ...   # empty once, fine when looked at again
async def test_quick_loading_is_chosen_only_when_it_reads_the_same(watch, check, site): ...
async def test_falls_back_to_the_browser_when_scripts_become_necessary(watch, check, site): ...
async def test_falls_back_to_the_browser_when_quick_loading_is_refused(watch, check, site): ...   # 403 to every visit without scripts
@pytest.mark.parametrize("meanwhile", ["edit", "pause", "delete"])
async def test_a_watch_changed_during_its_check_saves_nothing(watch, check, meanwhile): ...
async def test_a_stopped_browser_is_tried_again(watch, check): ...          # no problem shown after one failure of our own
async def test_stopping_gives_jobs_back(checker): ...
async def test_clean_up_keeps_pictures_that_are_in_use(db, store, clock): ...
async def test_preview_of_a_page_that_fails_says_why(client, checker, site): ...
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Stop it for real.** With `make up` running and a watch on the test site: `docker compose kill browser` during a check, then `docker compose kill checker` during another. Each time the app stays usable and the check finishes within 3 minutes. Write down both times in the commit message.
- [ ] **Step 6: Commit** with the message `Check pages on schedule and record what changed`.

---

### Task 5: Changes, wording and live updates

**Files:** `backend/app/changes/{service,routes,describe,difference}.py`, `backend/app/events.py`, tests

**Interfaces:**
- Produces:
  - `describe(changed: list[ChangedText]) -> str`. Milestone 4 uses it for alerts
  - `difference(before: str, after: str) -> list[Part]`, with `Part(kind: "same" | "removed" | "added" | "skipped", text: str)`

| Route | Gives |
|---|---|
| `GET /api/changes?before=&watch=` | 50 at a time, newest first: `id`, `watch: {id, name}`, `found_at`, `read`, `description` |
| `GET /api/changes/{id}` | Also each changed area with its `difference`, both pictures with boxes, and the page's address. Opening it doesn't mark it as read |
| `POST /api/changes/{id}/read`, `POST /api/changes/read-all` | 204 |
| `GET /api/attention` | Watches whose problem has failed 3 checks or more |
| `GET /api/events` | A stream (`text/event-stream`) of `{"kind": "watch" \| "change" \| "preview", "id"}` |

**Wording**

| Case | Example |
|---|---|
| Both texts at most 60 characters, on one line | `Delivery date: 14 January → 2 February` |
| Was empty | `On hold banner appeared: "On hold"` |
| Is now empty | `On hold banner is gone` |
| Longer | `Order list changed: 2 added, 1 removed` (counting lines) |
| Several areas | The first one, then ` and 2 more` |

**Difference:** by words, keeping punctuation and line breaks. Unchanged stretches of more than 5 lines become one `skipped` part that says how many lines. For texts above 50,000 characters, compare by lines.

**Live updates:** the code that saves something also calls `pg_notify` in the same transaction. The API has one listening connection for all open screens, and connects again when it's lost. Each stream sends a comment every 20 seconds, and ends when its sign-in has ended.

- [ ] **Step 1: Write the failing tests:** one per row of the wording table; `difference` for a changed date, an added line, Arabic text, 100 unchanged lines, and that joining `same` and `added` gives the new text (for 200 random pairs); paging without gaps while new changes arrive; an event arrives within 1 second of a change; no event when the transaction is undone; the stream ends within 30 seconds of signing out; streams go on after the database connection is lost.
- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend`.
- [ ] **Step 3: Implement.** Caddy must not hold back the stream: check it through Caddy, not only directly.
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Describe changes, and tell open screens about them`.

---

### Task 6: New watch

**Files:** `frontend/src/app/(app)/watches/new/*`, `components/picker/*`, `components/watch-form.tsx`, `components/live-updates.tsx`, `e2e/tests/watching.spec.ts`; `testsite` in the end-to-end stack, on the `pages` network

**Interfaces:**
- Consumes: the previews and watches routes; `GET /api/events`.
- Produces: `<Picker preview value onChange />` and `<WatchForm watch? />`, which task 7 uses for editing; `<LiveUpdates />`, which refreshes the current page at most once a second when an event arrives, and never while a form has unsaved input.

**The screen**, following "New watch" in the designs without its Login and "Tell me when" parts:

1. **Page** and a **Load page** button. While loading: "Opening the page…". On failure: the problem's wording, with what was typed still there.
2. **What to watch:** the picture. Tapping outlines the smallest element there. **Larger** and **Smaller** adjust it, and **Watch this** adds it to the list. **Whole page** is always there.
3. **The list:** each area with a name to edit, its current text, "May disappear" and Remove. The suggested name is the label or heading in front of the element, or else "Area 1".
4. **More options**, closed at first: name (the page's title), schedule, active hours and days, tags, loading, and a selector for experts.
5. **Start watching** leads to the new watch, which fills in live as its first check finishes.

**Rules for the picker**

- The picture starts as wide as the screen. **+** and **−** zoom to 100% of its real size, and it scrolls inside its own frame. The page around it never scrolls sideways.
- All picking happens in the browser with the element list; there's no waiting for the server.
- **Keyboard and screen readers:** a "Find text on the page" field lists elements whose text contains what's typed. Choosing one selects it like a tap does.
- If the page was cut off at 4,000 px, say so below the picture: "This page is longer than shown. Use “Find text” for the rest."
- Folding the phone keeps the typed address, the selection, the list and the zoom.

- [ ] **Step 1: Write the failing tests**

Vitest: choosing the smallest element at a point; Larger then Smaller returns to the same element; suggested names; finding by text ignores case and accents.

```ts
test("watch part of a page by tapping it")            // at 390 px: load, tap the date, Watch this, Start; its text appears
test("watch part of a page with the keyboard only")
test("larger and smaller change the selection")
test("a page that doesn't load says why and keeps the address")
test("folding keeps the selection")
test("watch the whole page")
```

Also run `checkScreen` on this screen, before and after loading, in all sizes and both modes.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh frontend e2e`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `make test`.** Expected: every group passes.
- [ ] **Step 5: Try the picker by hand** on three real public pages at 280 and 1280 px: a news article, a shop's product page and a long table. Fix what's awkward. Don't write the pages' names in the repo.
- [ ] **Step 6: Commit** with the message `Create watches by tapping on the page`.

---

### Task 7: Watches

**Files:** `frontend/src/app/(app)/watches/{page.tsx,[id]/*}`, `e2e/tests/watches.spec.ts`

**Interfaces:**
- Consumes: the watches and changes routes, `<WatchForm />`, `<LiveUpdates />`.

**Rules**

- **List:** as "Watches" in the designs: name, current text (one line; yellow while its last change is unread), and "Changed at 10:42, was 14 Jan", "No change for 12 days", "Paused", "Checking now…" or the problem in red. From 1024 px, two columns.
- Search, tag and state filters are in the address, so going back keeps them. They appear once there are more than 5 watches.
- **One watch:** its areas and texts, last and next check, the problem with what to do, its changes, and the actions Check now, Pause or Resume, Edit, Duplicate, Open page and Delete.
- **Delete** asks first, with the name: "Delete “Order 4821” and its history?" The confirming button is red.
- An `area_missing` problem has a **Pick it again** button that opens the edit screen with a freshly loaded page and that area selected for replacement.
- Times are in the account's time zone. Watch addresses open in a new tab with `rel="noopener noreferrer"`.
- The empty screen now has an **Add a watch** button, and so do the page headers.

- [ ] **Step 1: Write the failing tests**

```ts
test("the list shows text, changes and problems as they happen")   // change the test site, press Check now, no reload
test("search, filter, open a watch, go back: still filtered")
test("pause, resume, duplicate")
test("deleting asks first, and Escape cancels")
test("editing the schedule keeps the texts; replacing an area starts it again")
test("pick a missing area again")
test("a very long name, address and text fit at 280 px")           // no spaces to break at
```

Also `checkScreen` for the list (empty, full, with problems), one watch, and editing.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh e2e`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `make test`.** Expected: every group passes.
- [ ] **Step 5: Commit** with the message `Add the watches list and the watch screen`.

---

### Task 8: Changes

**Files:** `frontend/src/app/(app)/(changes)/*`, `components/{difference,picture}.tsx`, `(app)/settings/*`, `e2e/tests/changes.spec.ts`

**Interfaces:**
- Consumes: the changes, attention and pictures routes.

**Rules**

- **Home:** what needs the user on top (red), then changes grouped by day ("Today", "Yesterday", then the date). Unread ones have a dot and bold text, also described for screen readers. "Mark all as read" and "Show older".
- **One change:** the description as its heading, Before and After with the changed words in yellow (removed words struck through in Before), the pictures with the area outlined and a switch between before and after, and **Open page**. Seeing it marks it as read.
- From 600 px the list and the change are side by side, and each scrolls by itself. Below that, opening one replaces the list. Going back keeps the scroll position. Both widths use the same addresses, so folding the phone keeps the open change.
- New changes appear at the top by themselves, without moving what's being read.
- Colour is never the only sign: added words are `<ins>` and removed words are `<del>`.
- **Settings** gets "Keep pictures for": 30 days, 90 days, 1 year.

- [ ] **Step 1: Write the failing tests**

```ts
test("a change on the page appears on the home screen by itself")   // no reload, within 15 s of Check now
test("the change shows before, after and pictures with the area marked")
test("opening marks as read, and so does Mark all as read")
test("folding keeps the open change")
test("a problem appears on top after three failed checks, and goes when it's solved")
test("older changes load, and going back keeps the place")          // 120 changes put in the database directly
test("times and days follow the account's time zone")
test("Arabic text reads right to left inside its own part")         // dir="auto" on watched text
```

Also `checkScreen` for home (empty, full, with a problem) and one change.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh e2e`.
- [ ] **Step 3: Implement.** Watched text is shown only as text. Never as HTML.
- [ ] **Step 4: Run `make test`.** Expected: every group passes.
- [ ] **Step 5: Look at every new screen** at 280, 720 and 1280 px in light and dark, next to the designs.
- [ ] **Step 6: Commit** with the message `Show changes on the home screen`.

---

### Task 9: Prove it, and update the documents

- [ ] **Step 1: Leave it running.** With `make up`, 20 watches on the test site every 5 minutes for 2 hours, in the background. Every 10 minutes a script changes one page and briefly breaks another. Write down: changes missed (must be 0), false changes (must be 0), the longest delay after a check was due, and the memory of each container at the start and the end. If a container's memory grows by more than 30%, find out why before going on.
- [ ] **Step 2: Update `README.md`:** remove "Being built", say how much memory is needed according to step 1, and tell existing installations to run `make setup` before `make up`, because of `BROWSER_KEY`.
- [ ] **Step 3: Update `docs/PRD.md`:**
  - 4.4: "quick" loads only the page's HTML in the same browser, instead of not using a browser.
  - 4.4: the problems in task 3's table.
  - 4.8: the filters appear once there are more than 5 watches.
- [ ] **Step 4: Run `make test` and `make lint`.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Milestone 3: prove it runs, and update the documents`.

---

## After this plan

**Milestone 4 (Alerts)** adds app push and Telegram. It uses `describe`, the attention rule and `/sw.js`, and brings the key that encrypts stored secrets. It gets its own plan.
