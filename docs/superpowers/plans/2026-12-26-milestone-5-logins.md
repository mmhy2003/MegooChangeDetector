# Milestone 5: Logins Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The user signs in to a site once, inside the app, and watches can then check pages behind that login until the site ends the session. Then the user is asked to sign in again, or the app does it for them.

**Architecture:** The checker opens the login browser, because only the checker may talk to the `browser` container. It connects out to the API, and the API passes pictures and touches between it and the user's screen, so nothing new listens where a web page could reach it. A session is stored sealed and belongs to a login that any number of watches share. Nothing found by a check with a login is saved until the app has confirmed that it was still signed in.

**Tech Stack:** As in milestone 4, plus `websockets` for uvicorn. The checker's side of the connection uses `aiohttp`, which is already there.

**Spec:** `docs/PRD.md` (sections 4.2, 4.3, 4.4, 4.8, 4.9, 6 and 8), `docs/findings/milestone-1.md`. The spike in `spikes/m1/` shows a working login browser. Read it, but don't import from it.

## Global Constraints

- The Global Constraints of the milestone 2, 3 and 4 plans still apply.
- Passwords, what is typed into the login browser, cookies, tokens and sessions never appear in logs, errors, API answers or alerts. Pictures of the login browser are never stored.
- Sessions, usernames and passwords are sealed with `vault.seal`. A password can be replaced or deleted, but never read back.
- An expired session is never recorded as a change. A signed-out page never overwrites a session.
- Checks that share a login run one at a time.
- A watch with a login always loads in the browser, never quickly.
- Only one login browser is open at a time. It closes after 10 minutes without input.
- **Sign in for me** tries once per expiry, and not again until the user has signed in.
- No database connection stays open while waiting for a person, a site or a WebSocket.
- Left out on purpose: passkeys, sites that sign in with the browser's own password window, FlareSolverr (milestone 6).

## Where this differs from the PRD

Task 7 updates the PRD with these.

| PRD | This plan | Why |
|---|---|---|
| The API opens the login browser | The checker does | On the browser's network, the API could be reached by the pages being watched |
| The browser uses FlareSolverr's identity from the first sign-in | It uses its own. Milestone 6 decides | FlareSolverr 3.5.2 claims to be Chrome 152 and our browser is 161. A false version is a risk for every site, and only helps on those with Cloudflare. If milestone 6 changes it, some sites may ask to sign in again |
| Clear signs mean signed out, mixed ones are decided by the test page | The test page always decides | It costs one more page load, and a firewall's 403 no longer looks like an expired session |

## Review Focus

1. **After signing out, the site shows a public version of the page at the same address**, without a sign-in form. No change is recorded, and the user is asked to sign in. (Tasks 2 and 4)
2. **The user signs in again while a check is using the old session.** The new session isn't overwritten by the old one. (Task 4)
3. **A site's firewall or an outage answers 403 or 503 to someone who is signed in.** That's a problem with the site: the session is kept, and nobody is asked to sign in. (Task 4)
4. **The phone locks, loses its connection or is unfolded while signing in.** The page and what was typed are still there. (Tasks 3 and 6)
5. **The site has moved its sign-in page to another address, or someone else has taken it over.** The stored password isn't typed there. (Task 5)

## File Structure

```
backend/app/
  logins/  models.py  schemas.py  service.py  routes.py
           sessions.py     take a session out of a browser, and put it into one
           signed_in.py    is this page signed in? No database
           browser.py      the login browser: the remote page and what the user does
           job.py          runs it as a job, and connects it to the API
           bridge.py       in the API: passes messages between the user's screen and the checker
           automatic.py    Sign in for me
  checks/  run.py          gets a login
frontend/src/app/(app)/logins/     page.tsx  new/  [id]/
frontend/src/app/(login-browser)/logins/[id]/sign-in/   the whole screen, without the menu
frontend/src/components/login-browser/   the picture, touches, typing
testsite/testsite/logins.py        more kinds of sign-in
```

---

### Task 1: Try the skipped parts for real

**Needs from the product owner:** a phone, an https address for the app, a Telegram bot, and an account at a real site, best one that isn't important. They type passwords and tokens themselves; never ask for them. If they skip this again, write that down and go on: the risks then stay open until release.

- [ ] **Step 1: Sessions:** sign in to the site with the spike's `viewer.py`, then start `probe.py watch --minutes 30 --hours 24`. It runs by itself, so go on with step 2 and task 2. Success: still signed in after 24 hours, or a clear "signed out".
- [ ] **Step 2: Login browser on the phone:** does the keyboard open on the first tap? Is small text readable? Does it survive switching apps? Is the password kept out of the keyboard's suggestions? Does a sign-in code arrive in its boxes?
- [ ] **Step 3: Alerts:** the four open points in `docs/findings/milestone-4.md`.
- [ ] **Step 4: Write down the results** in `docs/findings/milestone-5.md` and `milestone-4.md`, without names of sites, tokens or addresses. If something doesn't work, change tasks 2 to 6 before building them.
- [ ] **Step 5: Commit** with the message `Try logins and alerts for real`.

---

### Task 2: Logins, sessions, and knowing who is signed in

**Files:** `backend/app/logins/{models,schemas,service,routes,sessions,signed_in}.py`, one migration, `testsite/testsite/logins.py`, tests in `backend/tests/logins/` and `backend/tests/pages/`. Also two open points from milestone 4: `backend/app/alerts/routes.py`, `(changes)/alert-notices.tsx`

**Interfaces:**
- Consumes: `seal`, `unseal`, `Chrome`, `identity`, `PageError`.
- Produces:

```python
class Login:   # table "login"
    id: UUID; name: str; sign_in_url: str; test_url: str | None
    state: "new" | "ready" | "signed_out"; signed_out_since: datetime | None
    session: bytes | None; session_version: int          # sealed; the version goes up with each sign-in by the user or for them
    marks: bytes | None                                   # sealed Marks
    when_expired: "ask" | "sign_in"
    username: bytes | None; password: bytes | None; password_origin: str | None   # task 5
    automatic_failed: bool

@dataclass(frozen=True)
class Session: storage_state: dict; session_storage: dict[str, dict[str, str]]   # origin -> items
async def open_context(browser, session: Session | None, *, width=1280, height=800, scale=1) -> BrowserContext
async def new_page(context, session: Session | None) -> Page        # with session storage already in it
async def capture(context, before: Session | None) -> Session

@dataclass(frozen=True)
class Marks: inside: list[str]; outside: list[str]; outside_url: str
class Verdict(StrEnum): SIGNED_IN; SIGNED_OUT; UNCLEAR
async def look(page, url: str) -> Seen                    # status, final address and lines of text. Raises PageError
def compare(inside: Seen, outside: Seen) -> Marks | None  # None: this page can be seen without signing in
def judge(seen: Seen, test_url: str, sign_in_url: str, marks: Marks) -> Verdict

async def save_session(db, login_id, version: int, session) -> bool   # False if someone signed in meanwhile
```

| Route | Does |
|---|---|
| `GET /api/logins` | Each with `id`, `name`, `sign_in_url`, `state`, `signed_out_since`, `when_expired`, `watches: [{id, name}]` |
| `POST /api/logins {"name", "sign_in_url"}`, `GET`, `PATCH`, `DELETE /api/logins/{id}` | Deleting pauses its watches and leaves them without a login |
| `GET`, `POST`, `PATCH /api/watches` | Also `login_id`, and `login: {id, name, state} \| null` when reading |

**Telling signed in from signed out**

In a trial this was right for all six storage kinds, and for a site that shows a public page at the same address:

1. When a session is saved, open the test page twice in new browsers: with the session, and without it. Take the lines of visible text of at most 60 characters. `inside` are those only seen with the session, `outside` those only seen without it. At most 50 of each.
2. No `inside` lines means that anyone can see this page: refuse it.
3. Later, the test page is signed out if it ends at the sign-in address or at `outside_url`, unless that is the test page itself, or if its status is 401.
4. Otherwise compare the share of `inside` lines that are there with the share of `outside` lines. More inside: signed in. More outside: signed out. Neither: `UNCLEAR`.
5. The verdict must stay the same for 1 second, because a slow page can look signed out at first. Wait at most 15 seconds.
6. Any other error status is a `PageError`, not a verdict.

**Rules**

- Restore session storage once per tab, before the site loads, through an empty page at the site's address. The spike's `open_page` shows how, and why.
- A session is at most 10 MB as JSON. Larger: "This site keeps too much in the browser to save it."
- Changing a watch's login raises its version, and its areas start again without a text: another account sees other things.
- `loading` is ignored for a watch with a login.
- **Open points from milestone 4:** routes that send a test alert or ask Telegram end their database session first. The home screen also shows a channel's problem when the channel is off in Settings but on for a watch.

- [ ] **Step 1: Write the failing tests.** The test site gets: `/same` (public and private content at one address, and a menu and footer that never change), `/two-step/login`, `/codes/login` (six boxes that react to key presses), `/framed/login` (the form and a dropdown in a frame of another origin), and `POST /control/firewall {"status"}`, which answers everyone with that status.

```python
@pytest.mark.parametrize("kind", ["cookie", "renewing", "local", "indexeddb", "session", "session-renewing", "same"])
async def test_a_saved_session_is_recognised_and_so_is_its_end(kind, ...): ...
async def test_a_renewed_token_is_not_undone_by_restoring(...): ...
async def test_a_page_that_anyone_can_see_is_no_test_page(...): ...
async def test_a_slow_page_does_not_look_signed_out(...): ...            # the content appears after 3 s
@pytest.mark.parametrize("status, code", [(403, "refused"), (429, "refused"), (503, "site_error")])
async def test_a_refusal_is_not_a_verdict(...): ...
def test_judging(...): ...       # orders changed, "Sign out" still there: signed in. Nothing left of either: UNCLEAR
async def test_an_older_check_cannot_save_over_a_new_sign_in(...): ...  # save_session is False
async def test_a_login_never_gives_away_its_session_or_password(client): ...   # every answer, and the raw database rows
async def test_deleting_a_login_pauses_its_watches(client): ...
async def test_changing_the_login_of_a_watch_starts_its_texts_again(client): ...
async def test_a_test_alert_holds_no_database_connection(...): ...
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages testsite`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Store logins, and tell whether a session is still signed in`.

---

### Task 3: The login browser

**Files:** `backend/app/logins/{browser,job,bridge}.py`, `backend/app/checker.py`, `backend/app/jobs/queue.py`, `backend/pyproject.toml` (`websockets`), `backend/tests/logins/`, `backend/tests/pages/`

**Interfaces:**
- Consumes: everything from task 2.
- Produces: `LoginBrowser(browser, login, session, send, idle_seconds=600)` with `handle(message)` and `close()`; a job of the kind `sign_in` with the login as its subject, in a lane of its own, one at a time

| Route | Does |
|---|---|
| `POST /api/logins/{id}/browser` | Makes the job. 409 `another_open` with the other login's name if one is open |
| `DELETE /api/logins/{id}/browser` | Closes it |
| `WS /api/logins/{id}/browser` | The user's screen |
| `WS /internal/login-browser/{id}` | The checker. Caddy only passes `/api/*` to the API, so it can't be reached from outside |

**Messages.** Pictures are binary JPEG messages, everything else is JSON.

| From the screen | From the checker |
|---|---|
| `size {w, h}`, `tap {x, y}`, `scroll {x, y, dx, dy}` | `page {url}`, `focus {editable, secret}` |
| `text {s}`, `key {k}`, `select {value}`, `answer {ok}` | `options {options}`, `question {text, can_cancel}` |
| `save` | `saving {step}`, `saved`, `not_saved {code}`, `closed {code}` |

**Rules**

- **Who may connect:** the screen needs the sign-in cookie, and an `Origin` with the same host as `Host`. Check the sign-in again every 20 seconds, as `events.py` does. The checker sends `Authorization: Bearer` with an HMAC of the login's id, made with a key derived from `ENCRYPTION_KEY`. The middleware `guard` doesn't run for WebSockets, so each route checks for itself.
- **Pictures:** use the live stream only to notice changes, and send a sharp screenshot at twice the scale. Never resize while a screenshot is being taken. Send only the newest picture; a slow phone skips some. The spike explains all three.
- **Typing:** real key presses for up to 50 characters, because code boxes that react to keys ignore inserted text (tried). Insert longer texts at once.
- **Dropdowns:** go down through embedded frames to the element under the finger (tried, also with a frame of another origin).
- **Pop-ups** take over the picture and the address, and give them back when they close. Questions from the page (`alert`, `confirm`) are shown to the user, not answered for them.
- **Another screen** connecting for the same login takes over. The first one is told "Open in another window".
- **Losing the screen** keeps the page for the rest of the 10 minutes. Losing the checker or the API closes it: "The sign-in was interrupted. Start again."
- **Size:** 200 to 1,600 px each way.

**Saving**

1. Take the session. Look at the test page with it: the login's own if it has one, or else the page that's open now.
2. If a login's old test page doesn't confirm it, try the page that's open now, which then becomes the test page.
3. Make new marks with `compare`. Then store session, marks and test page together, raise `session_version`, set the state to `ready`, and put a check job for each of its watches that isn't paused.

| Code | What it says |
|---|---|
| `not_signed_in` | "This page looks the same without signing in. Go to one that only you can see, such as your orders." |
| `not_reusable` | "This site doesn't let its session be used again, so it can't be watched. You can try once more." |
| `too_large` | See task 2 |
| `page_problem` | The title from `problems.py` |

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("kind", ["cookie", "indexeddb", "session", "tricky", "two-step", "codes", "framed"])
async def test_sign_in_and_save(kind, screen): ...              # through both WebSockets, at 280 px
async def test_the_picture_has_twice_the_pixels(screen): ...
async def test_the_page_survives_a_lost_connection_and_a_new_size(screen): ...
async def test_a_second_screen_takes_over(screen): ...
async def test_only_one_login_browser_at_a_time(client): ...
async def test_closes_after_ten_minutes_without_input(screen): ...      # with a short limit
async def test_a_page_that_anyone_can_see_is_not_saved(screen): ...
async def test_saving_starts_the_waiting_watches(screen, db): ...
@pytest.mark.parametrize("wrong", ["no cookie", "signed out", "other origin", "no key", "key of another login"])
async def test_strangers_cannot_connect(wrong): ...
async def test_signing_out_closes_the_screen(screen): ...
async def test_nothing_typed_reaches_a_log(screen, caplog): ... # level DEBUG, in the API and in the checker
async def test_checks_and_alerts_go_on_meanwhile(checker): ...
async def test_a_stopped_checker_says_so(screen): ...
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Sign in to a site through the app`.

---

### Task 4: Checking with a login

**Files:** `backend/app/checks/{run,problems}.py`, `backend/app/pages/{loading,preview,models,routes}.py`, `backend/app/jobs/{models,queue}.py`, `backend/app/watches/service.py`, `backend/app/alerts/*`, `backend/app/changes/routes.py`, one migration, tests

**Interfaces:**
- Produces:
  - `Job.group: UUID | None`, set by `queue.put(..., group=)`. `take` skips a job while another job of its group is taken
  - `open_page(browser, url, quickly, limit, session: Session | None = None)`
  - `schedule(db, watch, run_at, urgent=False)` in `watches/service.py`: the only place that puts a `check` job
  - `signed_out(db, login, now, channels)`, called in the transaction that notices it
  - Alert kind `sign_in`, with `login_id`. `watch_id` becomes optional

**One check with a login**

1. Open the page with the latest session, and read and decide as before, with the second look if something is missing.
2. **Does it matter?** If the texts are the same, nothing is missing, the answer was no error, and the session is unchanged (cookies with their expiry, and storage), then finish. Nothing needs confirming.
3. **Confirm:** open the test page in the same tab and `judge` it. If the page being watched is the test page, judge what's already there.
4. Signed in: save the result as usual, and the session with `save_session` if its version is still the same.
5. Signed out: look once more in a new browser with the stored session, because sites have hiccups. Still signed out: `signed_out(...)`. Save nothing else.
6. Unclear, or a `PageError` on the test page: save nothing from the page. The problem is that error, or `login_unclear`: "Can't tell whether you're still signed in" / "The site has changed. Sign in again, so that the app can learn what it looks like now."
7. A `PageError` 401 or 403 on the page being watched goes to step 3. If the test page says signed in, the site refuses just this page, and that's the problem.

**Rules**

- The limit for a check with a login is 150 seconds, and for a preview 110.
- **Waiting watches:** a watch whose login is `new` or `signed_out` has no check job, and isn't `paused`. `schedule` makes sure. Resume, edit and duplicate work, and "Check now" says "Sign in to Supplier portal first."
- `signed_out` sets the state and the time, removes the check jobs of its watches, tells open screens, and makes one alert. A second check that notices the same thing does nothing.
- **The alert:** title: the login's name. Body: "Signed you out. 3 watches wait until you sign in again." Path: `/logins/{id}/sign-in`. It goes to every channel that is ready and on in Settings or for one of its watches. In Telegram it has the button **Sign in**, if the app's address is known. One per expiry.
- `GET /api/attention` lists signed-out logins before watches. The watches of such a login don't show a problem of their own.
- `POST /api/previews` also takes `login_id`, uses the session, and saves it under the same rules. A preview without a login gets `needs_login: true` if it was refused with 401 or 403, or shows a password field.
- `group` is the login's id, for checks and previews. `take` holds `pg_advisory_xact_lock` while it chooses, so that two checkers can't both start one.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("kind", ["cookie", "renewing", "local", "indexeddb", "session", "session-renewing"])
async def test_ten_checks_after_one_sign_in(kind, ...): ...             # PRD 8.1 and 8.2
@pytest.mark.parametrize("kind", ["cookie", "local", "same"])
async def test_an_expired_session_is_one_alert_and_no_change(kind, ...): ...   # PRD 8.3, with three watches
async def test_signing_in_again_starts_the_watches(...): ...
async def test_a_signed_out_page_never_replaces_the_session(...): ...
async def test_a_sign_in_during_a_check_wins(...): ...
@pytest.mark.parametrize("status", [403, 429, 503])
async def test_a_refusal_keeps_the_session_and_asks_nobody(status, ...): ...
async def test_one_hiccup_does_not_sign_out(...): ...
async def test_checks_with_one_login_run_one_at_a_time(...): ...        # 6 watches, 2 lanes, 2 checkers: never 2 at once
async def test_other_watches_do_not_wait_for_them(...): ...
async def test_nothing_new_means_no_second_page_load(...): ...          # counts visits to the test page
async def test_a_waiting_watch_has_no_job_whatever_the_user_does(...): ...  # pause, resume, edit, duplicate, Telegram's Resume
async def test_a_preview_uses_and_renews_the_session(...): ...
async def test_a_preview_says_that_it_needs_a_login(...): ...
async def test_a_login_with_unreadable_session_asks_to_sign_in(...): ...    # ENCRYPTION_KEY has changed
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass, also the tests for watches without a login.
- [ ] **Step 5: Commit** with the message `Check pages behind a login, and notice when it has expired`.

---

### Task 5: Sign in for me

**Files:** `backend/app/logins/{automatic,job,service,routes}.py`, `backend/app/checks/run.py`, tests

**Interfaces:**
- Produces: `sign_in(browser, login, username, password) -> Session`, which raises `DidNotWork(reason)`

| Route | Does |
|---|---|
| `PUT /api/logins/{id}/automatic {"username", "password"}` | Makes a job that tries it. 202 |
| `DELETE /api/logins/{id}/automatic` | Back to **Ask me**, and forgets both |
| `GET /api/logins/{id}` | Also `automatic`: `off`, `trying`, `on` or `failed`, with a message. The username, never the password |

**Signing in**

1. Open the sign-in address in a new browser, without the old session.
2. Find the visible password field, also in embedded frames, and the last visible text or email field before it. Fill in both and press Enter.
3. If there's no password field: fill in the one field with `autocomplete="username"` or `"email"`, or `type="email"`, or whose name or id contains `user`, `email` or `login`. Press Enter, wait up to 15 seconds for the password field, fill it in and press Enter.
4. Wait until the page has moved on or 15 seconds have passed, then `judge` the test page.

**Rules**

- **Where the password goes:** at the first try, only to a page over https or on the same host as the sign-in address. That page's origin is stored as `password_origin`. Later it's typed there or nowhere.
- **Once:** when a check finds the login signed out, `automatic` is on and `automatic_failed` is false, it tries once, within the same job. If it works, new session, no alert, and the check starts again. If not, `automatic_failed` is true and `signed_out(...)` follows. Signing in through the login browser sets it back to false.
- If the checker is stopped while trying, the try counts: set `automatic_failed` before typing, and clear it after success.
- It can only be turned on once the user has signed in themselves, because it needs the test page and its marks. Before that: 409 `sign_in_first`.
- If the first try fails, nothing is kept and the setting stays **Ask me**.
- The reasons don't guess: `form_not_found`: "The app couldn't find where to type the username and password." `not_signed_in`: "The site didn't let the app in. The password may be wrong, or the site asked for a code." `moved`: "The sign-in page is somewhere else now, so the password wasn't typed." The alert says: "Signed you out, and signing in for you didn't work. 3 watches wait until you sign in again."
- No screenshots, also not of errors.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("kind", ["cookie", "local", "two-step", "framed"])
async def test_turning_it_on_and_recovering_from_an_expiry(kind, ...): ...   # PRD 8.4: no alert, no change
async def test_a_wrong_password_is_tried_once(...): ...                      # login_attempts, over 10 checks
async def test_a_code_or_challenge_means_asking_the_user(...): ...
async def test_after_the_user_has_signed_in_it_may_try_again(...): ...
async def test_a_checker_stopped_while_signing_in_does_not_try_twice(...): ...
async def test_the_password_is_not_typed_at_another_address(...): ...        # the sign-in page now redirects to another origin
async def test_the_password_is_not_typed_over_plain_http_elsewhere(...): ...
async def test_a_failed_first_try_keeps_nothing(...): ...
async def test_the_password_appears_nowhere(...): ...                        # logs at DEBUG, answers, database rows, alerts
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Sign in for the user when a session expires`.

---

### Task 6: The screens

**Files:** as in File Structure; `components/watch-form.tsx`, `watches/*`, `(changes)/*`; `e2e/tests/logins.spec.ts`; a `logins` group in `scripts/test.sh`

**Interfaces:**
- Consumes: all routes and messages above.

**Logins**

- **List:** name, host and state in words: "Signed in", "Signed out since yesterday at 10:42", "Not signed in yet". Signed-out ones are first and red, with **Sign in**.
- **New login:** name and sign-in address, then **Open the site**. It says once: "Your session is stored encrypted on your own server."
- **One login:** its state, **Sign in again**, its watches, and "When it expires": **Ask me** or **Sign in for me**. The second one shows the username and password fields, and says: "The app tries once. If the site asks for a code, it asks you." While it's trying: "Trying it now…".
- **Delete** names the watches that will be paused.

**The login browser**

- It fills the screen, without the app's menu. On top: the site's address with its host in bold, and **Close**. Below: **Keyboard** and **Save session**. At 600 px and wider the page is at most 1,280 × 800 px.
- First it explains in one line: "Sign in, go to a page that only you can see, then save." It can be put away.
- Port the spike's `viewer.html`: the hidden field that opens the keyboard, comparing the field with what it held before, following the visible part of the screen, scrolling by touch and wheel, connecting again after the phone was locked.
- A password field in the page makes the hidden field a password field too, or the phone's keyboard may learn it.
- **With a keyboard:** Enter on the picture starts typing into the site, and Tab then goes to the site. Escape ends that, so nobody is trapped.
- After saving: "Signed in. 3 watches are being checked." and a way back to where the user came from.

**Elsewhere**

- **Watch form:** "Login": none, a saved one, or "Add a login…", which comes back with everything typed still there. If the page seems to need one: "This page looks like it needs you to sign in." A login for the same host is offered first. With a login, "How to load the page" is hidden.
- **Watches and home:** "Waits for you to sign in to Supplier portal", with **Sign in**.

- [ ] **Step 1: Write the failing tests** in the browser against the test site, at 280 px unless it says otherwise

```ts
test("add a login, sign in with taps, and watch a page behind it")
test("a dropdown, a pop-up, code boxes and a form in a frame")
test("locking the phone and unfolding it keep what was typed")
test("the session expires: the home screen asks, signing in makes the watch go on")
test("sign in for me, turned on and off")
test("a page that anyone can see can't be saved")
test("the keyboard gets in and out of the site")                 // 1280 px
test("adding a login from the watch form keeps what was typed")
test("deleting a login says which watches are paused")
test("the password is typed into a password field")
test("the checker's door is closed from outside")                // http://caddy/internal/… is a 404 of the frontend
```

Also `checkScreen` for every new screen, at every size, in light and dark. For the login browser, the picture itself is left out of the size check.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh frontend e2e_logins`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `make test`.** Expected: every group passes.
- [ ] **Step 5: Look at the new screens** at 280, 720 and 1280 px in light and dark.
- [ ] **Step 6: Commit** with the message `Add the screens for logins`.

---

### Task 7: Prove it, and update the documents

- [ ] **Step 1: Endurance:** for 25 minutes, 10 watches with 3 logins on the test site (renewing cookie, session storage, `/same`), one check per minute each, sessions expiring every 5 minutes, one login with **Sign in for me**. Expected: no false change, no missed change, one alert per expiry, never two checks of one login at once, and memory of `checker` and `browser` that doesn't keep growing.
- [ ] **Step 2: Stop it for real:** `docker compose kill checker` during a check with a login, and while signing in. Expected: the session still works afterwards, and the screen says that the sign-in was interrupted.
- [ ] **Step 3: Search for secrets:** after the end-to-end tests, look in the logs of all containers for the test site's password, a session cookie and the username. Add this to `logs_have_no_secrets` in `scripts/test.sh`. Expected: none.
- [ ] **Step 4: With the product owner, if they want to:** sign in to the real site from task 1 on a phone, watch a page for a day, and sign in again after an expiry.
- [ ] **Step 5: Update** `README.md` (pages behind a login), `docs/PRD.md` ("Where this differs", and the diagram in section 7), and `docs/findings/milestone-5.md`.
- [ ] **Step 6: Run `make test` and `make lint`.** Expected: all pass.
- [ ] **Step 7: Commit** with the message `Milestone 5: prove logins, and update the documents`.

---

## After this plan

**Milestone 6 (Cloudflare)** starts with real Cloudflare sites, which were skipped in milestone 1. It decides whether the browser takes over FlareSolverr's identity, and what that means for saved sessions. It gets its own plan.
