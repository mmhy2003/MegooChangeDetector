# Milestone 6: Cloudflare Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When Cloudflare asks a check to prove that it isn't a robot, the app tries to get through with FlareSolverr, remembers what worked, and says honestly when it doesn't.

**Architecture:** FlareSolverr runs in a container of its own that only the checker can reach. A check first loads the page as always. Only if it's challenged does the checker ask FlareSolverr, and then it either uses the clearance in its own browser or reads the page that FlareSolverr got. What worked is remembered for each site. All of the app's contexts get their identity from one place, so that what the browser says about itself always fits together.

**Tech Stack:** As in milestone 5, plus `ghcr.io/flaresolverr/flaresolverr:v3.5.2`. The checker calls it with `aiohttp`.

**Spec:** `docs/PRD.md` (sections 4.5, 4.2, 6 and 7), `docs/findings/milestone-1.md` ("Cloudflare")

## Global Constraints

- The Global Constraints of the earlier plans still apply.
- **How far we go:** a consistent identity and FlareSolverr. No captcha-solving services, no proxies, no stealth plug-ins, and we don't hide `navigator.webdriver`. If a site still says no, the answer is no.
- FlareSolverr is never published, and is on a network with nothing but the checker. Its API has no password.
- `LOG_LEVEL=warning`: at the default level it writes every cookie to its log.
- Clearance and cookies are secrets: sealed in the database, never in logs, answers or alerts.
- One request to FlareSolverr at a time, 60 seconds at most. After it fails, that site is left alone for a while.
- A challenge is never recorded as a change, never ends a login, and never replaces a session.
- Everything works without FlareSolverr. Pages without a challenge are loaded exactly as before.

## What the trials showed

Tried on 26 December 2026 with Playwright 1.66.1 and FlareSolverr 3.5.2, on pages of our own.

| Question | Result |
|---|---|
| What does our browser say about itself? | `Chrome/161` in one header, `"HeadlessChrome";v="161"` in another. It gives itself away |
| And with only the user agent changed, as in milestone 1 and the PRD? | `Chrome/152` in one header and version 161 in the other. A real check would hardly believe that |
| With the launch option `channel: "chromium"` | "Chromium 161" everywhere, also in frames and workers. It can be sent along when connecting, in the header `x-playwright-launch-options` |
| With the DevTools command `Emulation.setUserAgentOverride` including `userAgentMetadata` | "Chromium 152" everywhere, exactly like FlareSolverr's own browser |
| Can a page inside FlareSolverr give it commands? | It reaches the API, but every command was refused, because pages can't send JSON there |
| Memory | 71 MB idle, at most 460 MB while loading a page. It works with all privileges dropped and a limit of 1 GB |
| Does it call anyone when it starts? | Google, by default. With `TEST_URL=about:blank` it doesn't |
| Time | 2 to 3 seconds for a page without a challenge. A browser of its own that stays open takes 0.4 |

What others say: Cloudflare's documentation ties clearance to "the specific visitor and device". FlareSolverr's says that "none of the captcha solvers work" at this time, and in December 2026 users report both that it works and that it fails. **So nobody can promise this. Task 1 finds out.**

## Where this differs from the PRD

| PRD | This plan | Why |
|---|---|---|
| All of the app's browsers use FlareSolverr's identity | Only for sites where its clearance is used | Claiming to be nine versions older has a cost everywhere, and a use only there |
| FlareSolverr always runs | It's off until it's turned on with `COMPOSE_PROFILES=cloudflare` in `.env`. The app says how when it first meets a challenge | 1 GB of download and up to 460 MB of memory, for something many people never need |
| Reading FlareSolverr's page | Its HTML is opened in our own browser, without scripts | Then picking, reading and pictures work with the code that's there |

## Review Focus

1. **The site renews its clearance or challenges only now and then.** No check in between is a change or an alert. (Task 3)
2. **FlareSolverr hangs, isn't there, or its browser doesn't start.** Checks of other sites go on, and this one says what's wrong. (Tasks 2 and 3)
3. **A site with a login is challenged.** The login isn't marked as signed out, and its session is neither lost nor filled with Cloudflare's cookies. (Task 4)
4. **A site that never lets us in.** We don't ask it again and again: tries get rarer, and there's one alert. (Task 3)
5. **An update of Playwright or FlareSolverr** changes a version. A test notices when what we claim no longer fits. (Tasks 1 and 2)

## File Structure

```
backend/app/
  pages/      identity.py     what each context says about itself, and the launch options
  cloudflare/ models.py       Clearance: what is known about a site
              solver.py       asks FlareSolverr. No database
              ways.py         which way to try, and what to remember
testsite/testsite/challenge.py    a stricter pretend challenge
compose.yaml                  flaresolverr, in the profile "cloudflare", on the network "solver"
```

---

### Task 1: One identity, and the test that decides

**Files:** `backend/app/pages/{identity,browser,loading}.py`, `backend/app/logins/sessions.py`, `testsite/testsite/app.py` (`/whoami`), `spikes/m1/{sessions,viewer,probe}.py`, tests

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True)
class Identity: user_agent: str; brands: tuple[tuple[str, str], ...] | None    # None: the browser's own
LAUNCH = {"channel": "chromium"}                       # goes along when connecting
def own_identity(browser) -> Identity
async def apply(page, identity: Identity) -> None      # setUserAgentOverride, only if it isn't our own
async def new_context(browser, identity: Identity, **options) -> BrowserContext   # every page in it gets the identity
```

- `/whoami` answers with what the visitor says about itself: the headers `user-agent` and `sec-ch-ua`, and from a script `userAgentData.brands`, also inside a frame and a worker.

**Rules**

- All contexts come from `new_context`: checks, previews, the login browser and **Sign in for me**. A test looks for `browser.new_context` anywhere else.
- `channel: "chromium"` is a different build than before. Compare memory over 50 pages with the milestone 3 numbers (132 to 136 MB at rest). If it needs more than twice as much, say so in the findings.

- [ ] **Step 1: Write the failing tests**

```python
async def test_says_the_same_everywhere(opened): ...                  # headers, page, frame, worker. "Headless" nowhere
async def test_another_identity_is_complete(...): ...                 # 152 in all of them, also in a pop-up
def test_every_context_gets_its_identity(): ...                       # searches the source
async def test_the_version_is_the_browsers_own(...): ...              # fails when Playwright is updated without a look at this
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh pages`.
- [ ] **Step 3: Implement**, also in the spike, so that the next step tests what the app would do.
- [ ] **Step 4: Run them again, and all older page tests.** Expected: all pass, and the same texts are read as before.
- [ ] **Step 5: Commit** with the message `Let the browser say the same about itself everywhere`.
- [ ] **Step 6: Real sites. Needs from the product owner:** 4 to 6 addresses of public pages with a Cloudflare check that they are allowed to visit, and if possible one behind a login. They go into `spikes/m1/sites.local.json`, which Git ignores. Run `probe.py once` three times over an hour, then `probe.py watch --minutes 30 --hours 6`. No page more often than that.
- [ ] **Step 7: Write down in `docs/findings/milestone-6.md`,** as "Site A", "Site B", what each way did: our browser alone, the clearance in our browser, and FlareSolverr's page.
- [ ] **Step 8: Decide:**

| Result | Then |
|---|---|
| Our browser alone gets through everywhere now | Stop after task 1 and tell the product owner. FlareSolverr isn't needed |
| The clearance works in our browser on at least one site | Build everything |
| Only FlareSolverr's page works | Leave out the clearance: in task 3 only the way `page`, in task 4 only cookies |
| Nothing works anywhere | Stop, and ask the product owner whether to keep FlareSolverr. Task 5's wording and the login browser are still worth building |
| The product owner skips the test | Build everything, and say in the README and the app that it's untested with real sites |

---

### Task 2: FlareSolverr

**Files:** `compose.yaml`, `compose.test.yaml`, `.env.example`, `backend/app/cloudflare/solver.py`, `backend/app/config.py`, `testsite/testsite/challenge.py`, tests

**Interfaces:**
- Produces:

```python
IDENTITY: Identity                            # of FlareSolverr's browser, for the version we pin
@dataclass(frozen=True)
class Solved: url: str; html: str; cookies: list[dict]      # cookies the way Playwright takes them
class NotSolved(Exception): reason: Literal["off", "busy", "blocked", "failed"]
class Solver:
    async def is_there() -> bool
    async def solve(url: str, cookies: Sequence[dict] = ()) -> Solved
```

- Test site: `/challenge/…` now ties clearance to the user agent **and** the version in `sec-ch-ua`. `POST /control/challenge {"name", "mode"}` with `mode` one of `off`, `passes`, `same_browser_only` (refuses the clearance anywhere else), `never`. `/challenge/page/{name}` and `/guarded/…` obey it, each test with a name of its own

**Rules**

- **Container:** profile `cloudflare`; network `solver`, which only the checker joins as well; no ports; `LOG_LEVEL=warning`; `TEST_URL=about:blank`; `init: true`; `cap_drop: [ALL]`; `mem_limit: 1g`; a health check on `/health`. The version is pinned.
- **Turning it on:** `COMPOSE_PROFILES=cloudflare` in `.env`, then `make up`. Turning it off again removes the container. `up.sh` passes `--remove-orphans` already; check that it does what it should with a profile.
- `off`: the name `flaresolverr` isn't known, or nothing answers within 3 seconds.
- **One at a time,** in the order of asking. Whoever has waited for 60 seconds gives up with `busy`.
- "session not created" in the answer means that its own browser didn't start: try once more, and don't blame the site. "Timeout after" and "Cloudflare has blocked" mean `blocked`. Everything else is `failed`. Its messages aren't logged, because they can contain the address.
- Give it only the cookies that a browser would send to this address. The spike's `to_flaresolverr_cookies` shows how.

- [ ] **Step 1: Write the failing tests.** Those with a pretend FlareSolverr go into the group `backend`; those with the real one into a new group `solver`, because it takes 1 GB.

```python
@pytest.mark.parametrize("answer, reason", [...])                     # off, blocked, failed
async def test_what_went_wrong(...): ...
async def test_tries_again_only_when_its_own_browser_did_not_start(...): ...
async def test_one_at_a_time_and_not_for_ever(...): ...
async def test_sends_only_the_cookies_of_this_site(...): ...          # not those of bank.com, notshop.com or api.shop.com
async def test_nothing_secret_is_logged(...): ...
# with the real one
async def test_passes_the_pretend_challenge(...): ...
async def test_our_claim_is_what_its_browser_says(...): ...           # /whoami through FlareSolverr equals IDENTITY
async def test_its_log_has_no_cookies(...): ...                       # also after an error
async def test_only_the_checker_can_reach_it(...): ...                # not from the browser, the API or the frontend
async def test_a_page_cannot_give_it_commands(...): ...               # as in the trial
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend solver testsite`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Add FlareSolverr, for those who turn it on`.

---

### Task 3: Getting through, and remembering how

**Files:** `backend/app/cloudflare/{models,ways}.py`, `backend/app/pages/{loading,preview}.py`, `backend/app/checks/{run,problems}.py`, one migration, tests

**Interfaces:**
- Consumes: `Solver`, `Identity`, `open_page`, `PageError("cloudflare")`.
- Produces:
  - `Clearance`: `host` (primary key), `way: "cookies" | "page" | None`, `cookies: bytes | None` (sealed), `solved_at`, `failures: int`, `leave_alone_until`
  - `through(browser, url, ...)`: an async context manager like `open_page`, which yields a page that isn't a challenge, or raises `PageError`
  - Problems `cloudflare` (FlareSolverr is off) and `cloudflare_blocked` (it was tried)

**One visit**

1. Load the page. If a clearance is stored for this host, use its cookies and FlareSolverr's identity. If `way` is `page`, still load it ourselves first: the site may have stopped asking.
2. No challenge: done. If it went without the clearance, forget it.
3. Challenged: if the site is to be left alone, raise `cloudflare_blocked`. If FlareSolverr is off, raise `cloudflare`.
4. Ask FlareSolverr. **Way `cookies`:** store its `cf_clearance` and `__cf_bm`, and load the page with them and its identity. Not challenged: remember this way.
5. Challenged again: **way `page`:** open the HTML that FlareSolverr got in our own browser at the same address, with scripts off. Styles and images may load. Remember this way, and from now on don't try `cookies` for 7 days.
6. FlareSolverr is `blocked`, or its page is a challenge as well: `failures` goes up, and the site is left alone for 1 hour, then 2, 4, 8, and at most 24. Each success starts this over.

**Rules**

- `busy` and `failed` don't count against the site: the check is tried again after 5 minutes, and the problem says so if it goes on.
- A watch that loads quickly goes to the browser first, as before. A page read with way `page` counts as read by the browser.
- The limits rise by 120 seconds for a visit that needs FlareSolverr.
- If the way changes and a text differs, that's a change like any other. It can be a false one, once. A missed one would be worse.
- A clearance belongs to a host and not to a watch, so that ten watches on one site ask once. Two visits to the same host don't both ask: the second waits for the first.

- [ ] **Step 1: Write the failing tests** against the test site, with the real FlareSolverr where it says so

```python
async def test_a_page_without_a_challenge_is_loaded_as_before(...): ...       # FlareSolverr isn't asked at all
async def test_clearance_is_used_and_then_reused(...): ...                    # real: 5 checks, asked once
async def test_falls_back_to_the_page_it_got(...): ...                        # real: same_browser_only
async def test_the_page_it_got_can_be_picked_from(...): ...                   # real: a preview, with boxes that fit the picture
async def test_a_site_that_never_lets_us_in_is_asked_less_and_less(...): ...  # 1, 2, 4, 8, 16, 24, 24 hours. One alert
async def test_a_challenge_is_never_a_change(...): ...                        # on, off and on again between checks
async def test_ten_watches_of_one_site_ask_once(...): ...
async def test_without_flaresolverr_it_says_how_to_turn_it_on(...): ...
async def test_a_hanging_flaresolverr_does_not_hold_up_other_sites(...): ...
async def test_a_site_that_stops_asking_is_visited_directly_again(...): ...
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages solver`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Get through Cloudflare's check where it lets us`.

---

### Task 4: Together with a login

**Files:** `backend/app/logins/{sessions,visits,browser,automatic}.py`, `backend/app/cloudflare/ways.py`, tests

**Interfaces:**
- Consumes: `through`, `visit`, `judge`, `LoginBrowser`.

**Rules**

- **Sessions stay clean:** `capture` leaves out `cf_clearance`, `__cf_bm`, `_cfuvid` and `cf_chl_*`. They belong to the clearance, and they change so often that every check would have to confirm the login. `CF_Authorization` stays: that one is a sign-in.
- **Way `cookies`:** the login's session, plus the clearance, with FlareSolverr's identity. If the site ends the session because of the new identity, the usual steps for an expired one follow, and the next sign-in happens with the identity that's needed.
- **Way `page`:** FlareSolverr gets the login's cookies for this site, for the page and for the test page. Its HTML of the test page is judged with the marks. Renewed cookies go into the session, if the verdict is "signed in". A login that keeps its session anywhere else than in cookies can't use this way.
- **Never signed out because of Cloudflare:** a verdict other than "signed in" on the way `page` is the problem `cloudflare_blocked`, not an expired session.
- **The login browser:** when the site's first page is a challenge, it says "Passing Cloudflare's check…", asks FlareSolverr, takes over clearance and identity, and loads the page again. If that fails, the user sees the challenge and can try it by hand.
- **Sign in for me** gets the clearance in the same way. A challenge that stays counts as "couldn't be opened" and not as the one try.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("mode", ["passes", "same_browser_only"])
async def test_a_page_behind_both(mode, ...): ...                             # real: 5 checks, and the session is still good
async def test_cloudflares_cookies_stay_out_of_the_session(...): ...          # and nothing new means no second page load
async def test_a_challenge_does_not_sign_out(...): ...                        # never, for 5 checks: ready, no sign-in alert
async def test_an_expired_session_behind_a_challenge_is_noticed(...): ...     # way cookies
async def test_signing_in_behind_a_challenge(...): ...                        # real: through the login browser
async def test_sign_in_for_me_behind_a_challenge(...): ...                    # real
async def test_a_login_in_local_storage_says_that_it_cannot(...): ...         # same_browser_only
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh pages solver`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass, also all tests from milestone 5.
- [ ] **Step 5: Commit** with the message `Use logins on sites behind Cloudflare`.

---

### Task 5: What the user sees

**Files:** `backend/app/checks/problems.py`, `backend/app/cloudflare/routes.py`, `(app)/settings/page.tsx`, `watches/[id]/page.tsx`, `components/{problem-panel,watch-form}.tsx`, `components/login-browser/*`, `e2e/tests/cloudflare.spec.ts`; a group `e2e_cloudflare`

**Interfaces:**
- Produces: `GET /api/cloudflare`: `{"state": "off" | "ready" | "not_answering"}`, asked by the checker once a minute and stored, because the API can't reach FlareSolverr

**Wording**

| Code | Title | What to do |
|---|---|---|
| `cloudflare` | Cloudflare asks for a check | "The app can try to pass it with FlareSolverr. On the server, set COMPOSE_PROFILES=cloudflare in .env and run “make up”." |
| `cloudflare_blocked` | Blocked by Cloudflare | "The site didn't accept the app's visit. It's tried again, less and less often. Some sites never allow it." |
| The same, with a login | Blocked by Cloudflare | The same, and a button **Sign in again**: "Passing the check yourself while signing in can help." |

- Settings gets a line "Cloudflare": off, with how to turn it on; ready; or not answering, with "look at “make logs”".
- A watch says when its page came by the way `page`: "Read with FlareSolverr."

- [ ] **Step 1: Write the failing tests**

```ts
test("a challenged page is picked from and watched")
test("without FlareSolverr, the watch and Settings say how to turn it on")
test("a site that never lets us in shows one problem, and offers to sign in if there's a login")
test("signing in to a site behind a challenge")
```

Also `checkScreen` for these states at every size, in light and dark.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh frontend e2e_cloudflare`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `make test`.** Expected: every group passes. The groups with the real FlareSolverr run after the others, because of its memory.
- [ ] **Step 5: Look at the screens** at 280, 720 and 1280 px in light and dark.
- [ ] **Step 6: Commit** with the message `Say what Cloudflare does, and what can be done`.

---

### Task 6: Prove it, and clean up

- [ ] **Step 1: Endurance:** for 25 minutes, 8 watches on 3 challenged hosts of the test site (`passes`, `same_browser_only`, `never`) and 4 on pages without a challenge, one check per minute each, and a new challenge every 5 minutes. Expected: no false change, no missed one, the unchallenged watches never wait longer than in milestone 3 (11.5 seconds), and `flaresolverr` stays below its limit.
- [ ] **Step 2: Stop it for real:** `docker compose kill flaresolverr` during a request. Expected: other checks go on, and this one is tried again.
- [ ] **Step 3: Real sites, if task 1 used them:** the same list with the finished app, for a day.
- [ ] **Step 4: Search all logs** for clearance cookies and session cookies, FlareSolverr's included. Expected: none.
- [ ] **Step 5: Delete `spikes/m1/`.** Its README says so: milestones 5 and 6 are built. Take it out of the README's table of folders.
- [ ] **Step 6: Update** `README.md` (turning it on, what to expect, memory), `docs/PRD.md` ("Where this differs"), and `docs/findings/milestone-6.md`.
- [ ] **Step 7: Run `make test` and `make lint`.** Expected: all pass.
- [ ] **Step 8: Commit** with the message `Milestone 6: prove it, and update the documents`.

---

## After this plan

**Milestone 7 (AI)** adds setup by describing what matters, filtering, and summaries in alerts, with LiteLLM. It needs a model from the product owner: a key for a hosted one, or a local one such as Ollama. It gets its own plan.
