# Milestone 1: Prove the Risky Parts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Find out whether saved sessions, a login browser on a phone, and FlareSolverr work as the PRD assumes, before anything is built on them.

**Architecture:** A small test site with sign-ins, expiring sessions and a fake challenge page, which later milestones keep using. Beside it, a throwaway spike in `spikes/m1/` that drives a Playwright browser container and FlareSolverr. Everything runs in Docker Compose on one network. The result is a findings document and a decision for each risk.

**Tech Stack:** Python 3.13, uv, FastAPI, Playwright 1.66.1, FlareSolverr 3.5.2, pytest, Docker Compose.

**Spec:** `docs/PRD.md` (sections 4.2, 4.5, 6 and 9)

**Scope:** Only `testsite/`, the findings document and the PRD updates are kept. `spikes/m1/` is deleted once milestones 5 and 6 are built. Do not import from it in product code.

## Global Constraints

- Playwright's Python package and browser image use the same version: `playwright==1.66.1` and `mcr.microsoft.com/playwright:v1.66.1-noble`.
- FlareSolverr is pinned: `ghcr.io/flaresolverr/flaresolverr:v3.5.2`. It and the browser are never published on a host port.
- The browser always uses FlareSolverr's user agent, including in the login browser.
- A session is saved back only after a check confirmed it was still signed in.
- Cookies, passwords and tokens never appear in logs, printed output or committed files.
- The GitHub repo is public. Real site names, addresses and screenshots stay in git-ignored files. Committed findings say "Site A", "Site B".
- The login browser must work at 280 px wide.
- Default test credentials: username `demo`, password `correct horse`.

## Review Focus

1. **The phone drops its connection mid sign-in**, for example while the user opens an authenticator app. Reconnecting should show the same page with what was typed still there. (Task 3)
2. **A site renews its session-storage token during a visit.** The next page load in that visit must keep the new token, not put the old one back. (Task 2)
3. **The page doesn't load at all.** The result is an error, not "signed out", and the saved session is unchanged. (Task 2)
4. **The phone is folded or unfolded mid sign-in.** The page resizes and keeps what was typed. (Task 3)
5. **A saved login holds cookies for other sites.** Only cookies for the page's own site may go to FlareSolverr. (Task 4)

## File Structure

```
testsite/                    kept
  pyproject.toml  Dockerfile
  testsite/app.py            routes: create_app()
  testsite/store.py          sessions, clearances, order values, counters
  testsite/pages.py          HTML for each page
  tests/test_testsite.py
spikes/m1/                   throwaway
  compose.yaml  Dockerfile  pyproject.toml  README.md  .gitignore
  sessions.py                capture, restore and check a session
  flaresolverr.py            FlareSolverr client and cookie conversion
  viewer.py  viewer.html     login browser
  probe.py                   command line for real sites
  sites.example.json
  tests/conftest.py  test_sessions.py  test_viewer.py  test_flaresolverr.py
docs/findings/milestone-1.md
```

---

### Task 1: Test site

**Files:** everything under `testsite/`

**Interfaces:**
- Produces: `create_app() -> FastAPI`, served on port 8000. The routes below are what later tasks use.

Sign-in kinds, each with `/{kind}/login` and `/{kind}/orders`:

| Kind | Where the session lives |
|---|---|
| `cookie` | `sid` cookie |
| `renewing` | `sid` cookie, replaced on every signed-in request. The old value stops working |
| `local` | `token` in local storage |
| `indexeddb` | `token` in IndexedDB, database `auth`, store `kv` |
| `session` | `token` in session storage |
| `tricky` | `sid` cookie. The sign-in page has `<select name="region">`, which must be set to `eu`, and a **Continue** button. That opens a pop-up with the username and password fields. On success the pop-up closes and the first page goes to `/tricky/orders` |
| `guarded` | As `cookie`, and accepts the same `sid`, but every page is behind the challenge |

Other routes:

| Route | Behaviour |
|---|---|
| `/challenge/orders` | The orders page behind the challenge, with no sign-in |
| `POST /api/{kind}/login`, `GET /api/orders` | Token sign-in, and data that needs `Authorization: Bearer <token>` |
| `GET /whoami` | JSON with the request's `user-agent` header |
| `POST /control/reset`, `POST /control/expire` | Reset everything; end all sessions |
| `POST /control/orders` | Set `delivery_date` and `status` |
| `GET /control/state` | JSON `{"sessions": int, "login_attempts": int}` |

The orders page shows `<h1>Your orders</h1>`, `<span id="delivery-date">14 January</span>` and `<span id="order-status">Confirmed</span>`. When signed out, cookie kinds redirect (302) to `/{kind}/login`; storage kinds do it from the page's script. Sign-in fields are `username` and `password`, and the button says "Log in".

**The fake challenge** answers 403 with the header `cf-mitigated: challenge` and the title `Just a moment...`, which are what Cloudflare sends and FlareSolverr looks for. Its script waits 1 second. If `navigator.webdriver` is false, it calls `POST /challenge/solve`, which sets a `cf_clearance` cookie tied to the request's user agent, then reloads. Clearance sent with a different user agent is refused.

- [ ] **Step 1: Write the failing tests** in `testsite/tests/test_testsite.py`, using FastAPI's `TestClient` on a fresh `create_app()` for each test, with `follow_redirects=False`

```python
def sign_in(client, kind="cookie", password="correct horse"):
    return client.post(f"/{kind}/login", data={"username": "demo", "password": password})

def test_signed_out_orders_redirect_to_login(client):
    r = client.get("/cookie/orders")
    assert (r.status_code, r.headers["location"]) == (302, "/cookie/login")

def test_cookie_sign_in_shows_orders(client):
    sign_in(client)
    assert '<span id="delivery-date">14 January</span>' in client.get("/cookie/orders").text

def test_wrong_password_is_refused_and_counted(client):
    assert sign_in(client, password="nope").status_code == 401
    assert client.get("/control/state").json() == {"sessions": 0, "login_attempts": 1}

def test_expire_signs_everyone_out(client):
    sign_in(client); client.post("/control/expire")
    assert client.get("/cookie/orders").status_code == 302

def test_renewing_cookie_replaces_the_old_one(client):
    sign_in(client, "renewing"); old = client.cookies["sid"]
    client.get("/renewing/orders")
    assert client.cookies["sid"] != old
    client.cookies.set("sid", old)
    assert client.get("/renewing/orders").status_code == 302

def test_token_is_needed_for_order_data(client):
    assert client.get("/api/orders").status_code == 401
    token = client.post("/api/local/login", json={"username": "demo", "password": "correct horse"}).json()["token"]
    assert client.get("/api/orders", headers={"Authorization": f"Bearer {token}"}).json()["delivery_date"] == "14 January"

def test_challenge_looks_like_cloudflare(client):
    r = client.get("/challenge/orders")
    assert (r.status_code, r.headers["cf-mitigated"]) == (403, "challenge")
    assert "<title>Just a moment...</title>" in r.text

def test_clearance_is_tied_to_the_user_agent(client):
    client.post("/challenge/solve", headers={"user-agent": "A"})
    assert client.get("/challenge/orders", headers={"user-agent": "A"}).status_code == 200
    assert client.get("/challenge/orders", headers={"user-agent": "B"}).status_code == 403

def test_control_changes_the_order(client):
    client.post("/control/orders", json={"delivery_date": "2 February", "status": "On hold"})
    sign_in(client)
    assert "2 February" in client.get("/cookie/orders").text
```

- [ ] **Step 2: Run them and see them fail.** Run: `cd testsite && uv run pytest -v`. Expected: FAIL, because `testsite.app` doesn't exist.
- [ ] **Step 3: Implement `create_app()`**, with state in one `Store` object per app so tests don't affect each other. Add a `Dockerfile` that runs it with uvicorn on `0.0.0.0:8000`.
- [ ] **Step 4: Run the tests again.** Expected: 9 passed.
- [ ] **Step 5: Commit** with the message `Add test site with sign-ins, expiry and a fake challenge`.

---

### Task 2: Saved sessions

**Files:**
- Create: `spikes/m1/compose.yaml`, `Dockerfile`, `pyproject.toml`, `.gitignore`, `sessions.py`, `tests/conftest.py`, `tests/test_sessions.py`

**Interfaces:**
- Consumes: the test site's routes, at `http://testsite:8000`.
- Produces, in `sessions.py`:

```python
@dataclass(frozen=True)
class SavedSession:
    storage_state: dict                        # Playwright's, including IndexedDB
    session_storage: dict[str, dict[str, str]] # origin -> items
    user_agent: str
    def to_json(self) -> str: ...
    @classmethod
    def from_json(cls, text: str) -> "SavedSession": ...

class PageState(StrEnum):
    SIGNED_IN = "signed_in"; SIGNED_OUT = "signed_out"; CHALLENGED = "challenged"; ERROR = "error"

@dataclass(frozen=True)
class CheckResult:
    state: PageState
    session: SavedSession   # updated only when state is SIGNED_IN

async def flaresolverr_identity() -> str   # `userAgent` from GET http://flaresolverr:8191/
async def open_context(browser, user_agent: str, saved: SavedSession | None = None,
                       width: int = 1280, height: int = 800, scale: float = 1) -> BrowserContext
async def capture(context, user_agent: str, previous: SavedSession | None = None) -> SavedSession
async def check(browser, saved: SavedSession, url: str, login_url: str, signed_in_text: str,
                timeout_ms: int = 15_000) -> CheckResult
```

- Produces, in `conftest.py`: async fixtures `browser` (connected to `ws://browser:3000/`), `user_agent` (from `flaresolverr_identity()`) and `site` (an `httpx.AsyncClient` for the test site, which calls `/control/reset` before each test). Also the helper `sign_in(page, kind)`, which fills in the form and waits for "Your orders".

**Compose services:** `testsite`; `browser`, running `npx -y playwright@1.66.1 run-server --port 3000 --host 0.0.0.0` with `init: true` and `shm_size: 1gb`; `flaresolverr`; and `spike`, on `python:3.13-slim` with this folder mounted. Each service has a health check, and `spike` waits for the other three. No service publishes a port.

`.gitignore` lists `sites.local.json`, `state/` and `results/`.

- [ ] **Step 1: Write the failing tests**

```python
ALL_KINDS = ["cookie", "renewing", "local", "indexeddb", "session"]

@pytest.mark.parametrize("kind", ALL_KINDS)
async def test_session_works_in_a_new_browser(browser, user_agent, site, kind):
    saved = await sign_in_and_capture(browser, user_agent, kind)
    saved = SavedSession.from_json(saved.to_json())
    for _ in range(3):
        result = await check_orders(browser, saved, kind)
        assert result.state == PageState.SIGNED_IN
        saved = result.session
    assert (await site.get("/control/state")).json()["login_attempts"] == 1

@pytest.mark.parametrize("kind", ALL_KINDS)
async def test_expired_session_is_signed_out_and_not_saved(browser, user_agent, site, kind):
    saved = await sign_in_and_capture(browser, user_agent, kind)
    await site.post("/control/expire")
    result = await check_orders(browser, saved, kind)
    assert result.state == PageState.SIGNED_OUT
    assert result.session == saved

async def test_page_that_does_not_load_is_an_error(browser, user_agent, site):
    saved = await sign_in_and_capture(browser, user_agent, "cookie")
    result = await check(browser, saved, "http://testsite:8999/orders", "http://testsite:8999/login", "Your orders")
    assert result.state == PageState.ERROR
    assert result.session == saved

async def test_challenge_is_not_signed_out(browser, user_agent, site):
    saved = await sign_in_and_capture(browser, user_agent, "cookie")
    result = await check_orders(browser, saved, "guarded")
    assert result.state == PageState.CHALLENGED

async def test_token_renewed_during_a_visit_is_kept(browser, user_agent, site):
    saved = await sign_in_and_capture(browser, user_agent, "session")
    context = await open_context(browser, user_agent, saved)
    page = await context.new_page()
    await page.goto(f"{SITE}/whoami")
    await page.evaluate("sessionStorage.setItem('token', 'renewed')")
    await page.reload()
    assert await page.evaluate("sessionStorage.getItem('token')") == "renewed"
    again = await capture(context, user_agent, saved)
    assert again.session_storage[SITE] == {"token": "renewed"}

async def test_browser_presents_flaresolverr_identity(browser, user_agent, site):
    page = await (await open_context(browser, user_agent)).new_page()
    assert (await (await page.goto(f"{SITE}/whoami")).json())["user-agent"] == user_agent
    assert await page.evaluate("navigator.userAgent") == user_agent
```

`SITE` is `http://testsite:8000`. Define `sign_in_and_capture(browser, user_agent, kind)` and `check_orders(browser, saved, kind)` in the test file as thin wrappers.

- [ ] **Step 2: Run them and see them fail.** Run: `docker compose -f spikes/m1/compose.yaml run --rm --build spike pytest tests/test_sessions.py -v`. Expected: FAIL, because `sessions` doesn't exist.
- [ ] **Step 3: Implement `sessions.py`**
  - `capture` uses `storage_state(indexed_db=True)`. It then reads `sessionStorage` from every open page and keeps `previous` entries for sites that aren't open.
  - `open_context` restores session storage with an init script. That script runs on every page load, so it must write only once per tab:

```js
(saved => {
  const items = saved[location.origin];
  if (!items || sessionStorage.getItem('__restored')) return;
  for (const [k, v] of Object.entries(items)) sessionStorage.setItem(k, v);
  sessionStorage.setItem('__restored', '1');
})(/* JSON of session_storage */)
```

  - `capture` leaves out the `__restored` entry.
  - `check` decides in this order: load failed or status 500 and above → `ERROR`; header `cf-mitigated: challenge` → `CHALLENGED`; `signed_in_text` visible → `SIGNED_IN`; address is now `login_url`, a password field is visible, or the status is 401 or 403 → `SIGNED_OUT`. If nothing matches before the timeout → `ERROR`.
- [ ] **Step 4: Run the tests again.** Expected: 14 passed. If a kind of storage can't be made to work, stop: this is a finding for Task 5 and goes to the product owner.
- [ ] **Step 5: Commit** with the message `Spike: save, reuse and renew login sessions`.

---

### Task 3: Login browser

**Files:**
- Create: `spikes/m1/viewer.py`, `viewer.html`, `tests/test_viewer.py`
- Modify: `spikes/m1/README.md` with how to open it on a phone

**Interfaces:**
- Consumes: `flaresolverr_identity`, `open_context`, `capture`, `check`, `SavedSession` from Task 2.
- Produces: `create_viewer(browser, user_agent: str, start_url: str, test_text: str, save_to: Path, token: str) -> FastAPI`. It has `GET /?token=…` and a WebSocket at `/ws?token=…`; a wrong token gets 403. From the command line: `python viewer.py --url … --text … --save-to state/NAME.json`, which prints an address with a random token and listens on port 8020.

**How it works**

- The picture is `page.screencast.start(on_frame=…)` from Playwright, sent as binary messages. Context `scale` is 2, and the screencast `size` is twice the page size, so text is readable on a phone.
- The remote page is as wide as the viewer and as tall as the space left for it.
- The viewer page has a title bar, the picture, a **Keyboard** button and a **Save session** button. A tap moves focus to an off-screen text field in the same touch event, because phones only open the keyboard that way. If the remote page then reports that the tapped element isn't editable, the field loses focus.
- The remote page belongs to the viewer app, not to a connection. A new connection takes over from the old one. The page closes after 10 minutes without input.

| From viewer | From server |
|---|---|
| `{"t":"size","w":280,"h":500}` (first message, and on every resize) | binary: a JPEG picture |
| `{"t":"tap","x":10,"y":20}` in remote page pixels | `{"t":"focus","editable":true}` |
| `{"t":"scroll","x":10,"y":20,"dx":0,"dy":120}` | `{"t":"options","options":[{"value":"eu","label":"Europe"}]}` |
| `{"t":"text","s":"abc"}` and `{"t":"key","k":"Backspace"}` | `{"t":"page","url":"…"}` |
| `{"t":"select","value":"eu"}` | `{"t":"saved","ok":true}` |
| `{"t":"save"}` | |

- **Dropdowns:** the browser draws an open `<select>` outside the page, so it may not be in the picture. When a tap lands on one, don't click it. Send `options` instead, show them as a list in the viewer, and apply the answer with Playwright's `select_option`.
- **Pop-ups:** show the newest page of the context, and go back to the previous one when it closes.
- **Save:** capture the session, then run `check` with it in a new context. Its `url` is the page showing now, its `login_url` is `start_url`, and its `signed_in_text` is `test_text`. Write the file, with permissions `0600`, only if the result is `SIGNED_IN`.

- [ ] **Step 1: Write the failing tests.** The fixture `viewer` runs `create_viewer` under uvicorn on port 8020 inside the test container and gives its address by container IP, so the remote browser can open it. `Phone` is a small helper in the test file: it opens the viewer page in a context of 280 × 653 with `has_touch=True`, and `phone.tap(selector)` finds that element's position in the remote page and touches the same spot on the picture. `phone.type(text)` types into the focused viewer page.

```python
async def test_sign_in_and_save_at_280px(viewer, phone, tmp_path):
    await phone.open(viewer("/cookie/login", save_to=tmp_path / "s.json"))
    await phone.tap("[name=username]"); await phone.type("demo")
    await phone.tap("[name=password]"); await phone.type("correct horse")
    await phone.tap("text=Log in")
    await phone.wait_for_remote("/cookie/orders")
    await phone.save()
    assert await phone.message() == "Session saved"
    assert SavedSession.from_json((tmp_path / "s.json").read_text()).storage_state["cookies"]

async def test_dropdown_and_popup(viewer, phone, tmp_path):
    await phone.open(viewer("/tricky/login", save_to=tmp_path / "s.json"))
    await phone.tap("[name=region]"); await phone.choose("Europe")
    await phone.tap("text=Continue")
    await phone.wait_for_remote("/tricky/popup")
    await phone.tap("[name=username]"); await phone.type("demo")
    await phone.tap("[name=password]"); await phone.type("correct horse")
    await phone.tap("text=Log in")
    await phone.wait_for_remote("/tricky/orders")

async def test_saving_while_signed_out_is_refused(viewer, phone, tmp_path):
    await phone.open(viewer("/cookie/login", save_to=tmp_path / "s.json"))
    await phone.save()
    assert await phone.message() == "You're not signed in yet"
    assert not (tmp_path / "s.json").exists()

async def test_reconnecting_keeps_the_page(viewer, phone):
    await phone.open(viewer("/cookie/login"))
    await phone.tap("[name=username]"); await phone.type("demo")
    await phone.reload()
    assert await phone.remote_value("[name=username]") == "demo"

async def test_unfolding_keeps_what_was_typed(viewer, phone):
    await phone.open(viewer("/cookie/login"))
    await phone.tap("[name=username]"); await phone.type("demo")
    await phone.resize(720, 800)
    assert await phone.remote_width() == 720
    assert await phone.remote_value("[name=username]") == "demo"

async def test_viewer_fits_280px(viewer, phone):
    await phone.open(viewer("/cookie/login"))
    assert await phone.page.evaluate("document.documentElement.scrollWidth") == 280

async def test_wrong_token_is_refused(viewer):
    async with httpx.AsyncClient() as c:
        assert (await c.get(viewer("/cookie/login", token="wrong"))).status_code == 403
```

- [ ] **Step 2: Run them and see them fail.** Run: `docker compose -f spikes/m1/compose.yaml run --rm spike pytest tests/test_viewer.py -v`. Expected: FAIL, because `viewer` doesn't exist.
- [ ] **Step 3: Implement the viewer** as described above.
- [ ] **Step 4: Run the tests again.** Expected: 7 passed.
- [ ] **Step 5: Try it on a real phone** on the same network. Run: `docker compose -f spikes/m1/compose.yaml run --rm -p 8020:8020 spike python viewer.py --url http://testsite:8000/tricky/login --text "Your orders" --save-to state/tricky.json`, then open the printed address using the computer's network address. This step needs the product owner's phone. Note whether the keyboard opens on the first tap, whether text is readable, and roughly how long a tap takes to show.
- [ ] **Step 6: Commit** with the message `Spike: login browser that works at 280 px`.

---

### Task 4: FlareSolverr and the probe

**Files:**
- Create: `spikes/m1/flaresolverr.py`, `probe.py`, `sites.example.json`, `tests/test_flaresolverr.py`

**Interfaces:**
- Consumes: `flaresolverr_identity`, `open_context`, `check`, `SavedSession`, `PageState` from Task 2.
- Produces, in `flaresolverr.py`:

```python
@dataclass(frozen=True)
class Solved:
    html: str; cookies: list[dict]; user_agent: str; title: str

async def solve(url: str, cookies: list[dict] = (), timeout_ms: int = 60_000) -> Solved  # raises SolveFailed
def to_playwright_cookies(cookies: list[dict]) -> list[dict]
def to_flaresolverr_cookies(saved: SavedSession, url: str) -> list[dict]
def add_clearance(saved: SavedSession, cookies: list[dict]) -> SavedSession
```

- Produces, in `probe.py`: `probe(browser, site: Site) -> dict[str, Outcome]` with the keys `direct`, `handoff` and `flaresolverr_page`. `Outcome` is `ok`, `challenged`, `signed_out` or `error`.

| Way of loading | What it does |
|---|---|
| `direct` | Our browser with the saved session |
| `handoff` | `solve(url)` without cookies, add only the `cf_clearance` and `__cf_bm` cookies to the session, then load the page in our browser |
| `flaresolverr_page` | `solve(url, cookies)` with the login's cookies for that site, then look for the expected text in the returned page |

Things to know about FlareSolverr 3.5.2: it always reports status 200, so recognise an unsolved challenge by the title `Just a moment...`. When it gives up on a challenge it reports an error saying it timed out, which counts as `challenged`. Any other failure is `error`. Its cookies use `expiry`, while Playwright uses `expires`, with `-1` for none. It opens the address once without the cookies before adding them and reloading.

- [ ] **Step 1: Write the failing tests**

```python
def test_cookie_conversion():
    assert to_playwright_cookies([{"name": "a", "value": "1", "domain": "x.com", "path": "/", "expiry": 99}])[0]["expires"] == 99
    assert to_playwright_cookies([{"name": "a", "value": "1", "domain": "x.com", "path": "/"}])[0]["expires"] == -1

def test_only_this_sites_cookies_are_sent():
    saved = session_with_cookies(("mine", ".shop.com"), ("sub", "www.shop.com"),
                                 ("other", "bank.com"), ("lookalike", "notshop.com"), ("sibling", "api.shop.com"))
    names = {c["name"] for c in to_flaresolverr_cookies(saved, "https://www.shop.com/orders")}
    assert names == {"mine", "sub"}

async def test_our_browser_is_challenged(browser, user_agent, site):
    assert (await probe(browser, public_site("/challenge/orders")))["direct"] == "challenged"

async def test_clearance_moves_to_our_browser(browser, user_agent, site):
    assert (await probe(browser, public_site("/challenge/orders")))["handoff"] == "ok"

async def test_clearance_and_login_work_together(browser, user_agent, site):
    result = await probe(browser, await signed_in_site(browser, user_agent, "guarded"))
    assert result == {"direct": "challenged", "handoff": "ok", "flaresolverr_page": "ok"}

async def test_unreachable_page_is_an_error(browser, user_agent, site):
    result = await probe(browser, public_site("http://testsite:8999/"))
    assert set(result.values()) == {"error"}
```

`signed_in_site` signs in at `/cookie/login`, which shares its sessions with `guarded`.

- [ ] **Step 2: Run them and see them fail.** Run: `docker compose -f spikes/m1/compose.yaml run --rm spike pytest tests/test_flaresolverr.py -v`. Expected: FAIL, because `flaresolverr` doesn't exist.
- [ ] **Step 3: Implement both files.** `probe.py` reads `sites.local.json`, in the same shape as the example:

```json
[{"label": "Site A", "url": "https://…", "login_url": "https://… or null",
  "expected_text": "text shown only when the page loaded properly", "session": "state/site-a.json or null"}]
```

It has two commands. `python probe.py once` prints a table of labels and outcomes. `python probe.py watch --minutes 30 --hours 24` repeats `direct`, and uses `handoff` when that is challenged. It saves renewed sessions and adds one line per check to `results/LABEL.jsonl` with only the time, label, way and outcome.

- [ ] **Step 4: Run the tests again.** Expected: 6 passed.
- [ ] **Step 5: Run all spike tests**, one command per file at the same time, each with its own Compose project (`-p m1-sessions`, `-p m1-viewer`, `-p m1-flaresolverr`), because they share the test site's state. Expected: 27 passed. Then run `down` for each project.
- [ ] **Step 6: Commit** with the message `Spike: FlareSolverr handoff and site probe`.

---

### Task 5: Real sites, findings and decisions

**Files:**
- Create: `docs/findings/milestone-1.md`
- Modify: `docs/PRD.md` (4.2, 4.5 and 9, only where the findings change them)

**Needs from the product owner:** two or three real sites, at least one with a login and one behind Cloudflare, and their own sign-in on each. Never ask for their passwords; they type them into the login browser themselves.

- [ ] **Step 1: Ask for the sites** and write `sites.local.json`. Check that `git check-ignore spikes/m1/sites.local.json` prints the path.
- [ ] **Step 2: Have the product owner sign in** to each login site through the viewer on their phone. Record whether it worked, and what got in the way.
- [ ] **Step 3: Run `python probe.py once`** from the home network. Repeat on a rented server if one is available, with a session made there. If not, write "not tested" in the findings.
- [ ] **Step 4: Run `python probe.py watch --minutes 30 --hours 24`** in the background, and carry on once it ends.
- [ ] **Step 5: Write `docs/findings/milestone-1.md`** with one section per risk. Each has what was tested, the results by site label and place, what surprised us, and one line: **Continue**, **Change** or **Stop**. Under Cloudflare, also record the Chromium version of each browser (`browser.version`, and the number in FlareSolverr's identity), because a mismatch may give our browser away. Use these marks:

| Risk | Continue when |
|---|---|
| Saved sessions | All five storage kinds pass, and the named login site is still signed in after 24 hours without another sign-in |
| Login browser | The product owner signed in to a real site on their phone at the narrow width |
| Cloudflare | `handoff` or `flaresolverr_page` is `ok` on the named Cloudflare site |

If the site itself ends sessions sooner than 24 hours for everyone, record how long it lasted and let the product owner judge.

- [ ] **Step 6: Check nothing private is included.** Search the findings and `git diff --staged` for every address in `sites.local.json`. Expected: no matches.
- [ ] **Step 7: Take the findings to the product owner**, with a recommendation for anything that isn't **Continue**. Update the PRD with what they decide.
- [ ] **Step 8: Commit** with the message `Record milestone 1 findings and update the PRD`.

---

## After this plan

Each later milestone gets its own plan, written when the one before it is done.

| Milestone | Depends on these findings? |
|---|---|
| 2. Foundation, 3. Watching, 4. Alerts | No. They can start while the 24-hour run is going |
| 5. Logins | Yes: storage, identity and login browser |
| 6. Cloudflare | Yes: which way of loading works, if any |
| 7. AI, 8. Finish | No |
