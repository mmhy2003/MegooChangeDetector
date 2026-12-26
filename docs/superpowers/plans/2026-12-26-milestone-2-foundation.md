# Milestone 2: Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An installable, empty MegooChangeDetector that starts with two commands, has one protected account, and looks right from a folded phone to a desktop.

**Architecture:** Caddy serves one address and sends `/api/*` to FastAPI and the rest to Next.js. FastAPI keeps the account and its sign-ins in PostgreSQL. Next.js asks FastAPI on the server whether you're signed in before it draws a page. The checker, browser and FlareSolverr containers arrive with the milestones that use them.

**Tech Stack:** Python 3.13, uv, FastAPI 0.168, SQLAlchemy 2.1 (async, asyncpg), Alembic 1.20, PostgreSQL 18, Node 24, pnpm, Next.js 16, Tailwind 4, shadcn (Radix), Lucide, next-themes, Vitest, Playwright 1.66.1, Caddy 2.

**Spec:** `docs/PRD.md` (sections 4.1, 4.10, 5, 6 and 7), `docs/design/screens.html`, `docs/design/logo.svg`

## Global Constraints

- One account. No usernames, roles or sign-ups.
- Every screen works at 280, 344, 390, 720 and 1280 px without sideways scrolling. Touch targets are at least 44 px.
- Layout widths: under 600 px, tabs at the bottom; 600 to 1023 px, a narrow icon menu; 1024 px and up, a full side menu.
- Navigation, in this order: Changes (home), Watches, Logins, Settings.
- Text contrast meets WCAG AA. Everything works by keyboard. Reduced-motion settings are respected.
- Yellow marks changed words, and is the main button only in dark mode. Red is only for things that need the user, and for confirming a deletion.
- Typeface: Schibsted Grotesk, served by the app. No request from the user's browser goes to another company.
- Wording is plain and says what happened and what to do.
- Passwords, codes and sign-in tokens never appear in logs, error messages or API responses.
- Only Caddy publishes ports. The database is on a network that only the backend can reach.
- Every error from the API has the form `{"detail": {"code": "wrong_password", "message": "That password isn't right."}}`. Screens show `message` as it is.
- Don't import anything from `spikes/`.

## Review Focus

1. **`make setup` or `make up` is run again on a working installation.** Secrets, settings and data stay as they were. (Task 4)
2. **The sign-in ends while the app is open**, or the password was changed on another device. The next action leads to the sign-in screen, and signing in returns to the same page. (Task 5)
3. **The app is opened over plain http from another device at home**, not as `localhost`. Setup and sign-in work. (Tasks 4 and 5)
4. **The setup form is sent twice at once**, by a double tap or two devices. One account is created and the other request gets a clear answer. (Task 2)
5. **The password has Arabic letters, accents or spaces, or is very long**, and is typed on a different device. It still matches. (Task 2)

## File Structure

```
backend/
  Dockerfile  pyproject.toml  alembic.ini
  app/main.py          create_app(), error format, sign-in guard
  app/config.py        Settings
  app/db.py            engine, get_db, Base
  app/errors.py        AppError
  app/cli.py           setup-code, reset-password
  app/account/         models.py  service.py  routes.py  throttle.py
  migrations/          env.py  versions/
  tests/               conftest.py  test_health.py  test_account.py  test_cli.py
frontend/
  Dockerfile  package.json  next.config.ts
  src/app/layout.tsx  globals.css  manifest.ts  error.tsx
  src/app/(app)/       layout.tsx  page.tsx  watches/  logins/  settings/
  src/app/(account)/   setup/  sign-in/
  src/components/      app-nav.tsx  empty-state.tsx  logo.tsx  theme-choice.tsx  ui/ (shadcn)
  src/lib/             api.ts  server-api.ts  navigation.ts
  public/              sw.js  offline.html  icons/
  scripts/icons.mjs
e2e/                   package.json  playwright.config.ts  tests/
caddy/Caddyfile
compose.yaml  compose.dev.yaml  compose.test.yaml
scripts/setup.sh  scripts/test.sh  scripts/test-setup.sh
.env.example  Makefile  README.md
```

---

### Task 1: Backend and database

**Files:** `backend/` except `app/account/` and `app/cli.py`; `compose.test.yaml`

**Interfaces:**
- Produces:
  - `Settings` with `database_url: str`, `secret_key: str` (at least 32 characters), read from the environment, and `get_settings() -> Settings`
  - `Base`, and `get_db() -> AsyncIterator[AsyncSession]`, which commits when the request succeeds and rolls back when it fails
  - `AppError(status: int, code: str, message: str, headers: dict[str, str] | None = None)`
  - `create_app() -> FastAPI`, with interactive API docs switched off
  - Test fixtures `client` (an `httpx2.AsyncClient` on the app) and `db`. Every test starts with empty tables
  - `compose.test.yaml` with services `db` (`postgres:18-alpine`, data in memory) and `backend-tests`

`GET /api/health` runs `SELECT 1`. It answers 200 `{"status": "ok"}`, or 503 with code `database_unavailable` and message "The database isn't answering."

- [ ] **Step 1: Write the failing tests** in `tests/test_health.py`

```python
async def test_health(client):
    r = await client.get("/api/health")
    assert (r.status_code, r.json()) == (200, {"status": "ok"})

async def test_health_when_the_database_is_down(client_without_database):
    r = await client_without_database.get("/api/health")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "database_unavailable"

async def test_unknown_address_uses_the_error_format(client):
    assert (await client.get("/api/nothing")).json()["detail"]["code"] == "not_found"

async def test_invalid_input_uses_the_error_format(app):
    # add a throwaway POST route with a required field to this app, then send {}
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_input"

def test_migrations_match_the_models(database_url):
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)   # raises if a migration is missing
```

- [ ] **Step 2: Run them and see them fail.** Run: `docker compose -p megoo-test-backend -f compose.test.yaml run --rm --build backend-tests`. Expected: FAIL, because `app.main` doesn't exist.
- [ ] **Step 3: Implement.** Tests build the tables with the migrations, not `create_all`. The production image runs as a user without root rights and starts with `alembic upgrade head`, then `uvicorn app.main:create_app --factory --proxy-headers --forwarded-allow-ips='*'`. That is safe because only Caddy can reach it. Add `tzdata` to the dependencies: the slim image has no time zones.
- [ ] **Step 4: Run the tests again.** Expected: 5 passed.
- [ ] **Step 5: Commit** with the message `Add backend with database, migrations and health check`.

---

### Task 2: The account

**Files:** `backend/app/account/*`, `backend/app/cli.py`, one migration, `tests/test_account.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: everything Task 1 produces.
- Produces: the routes below, `require_account` (a dependency giving the `Account`, or 401 `signed_out`), and `setup_code(secret_key: str) -> str`.

| Route | Body | Success | Errors |
|---|---|---|---|
| `GET /api/account/status` | | `{"state": "setup" \| "signed_out" \| "signed_in"}` | |
| `POST /api/account/setup` | `code`, `password`, `timezone` | 201, signed in | 403 `wrong_code`, 409 `already_set_up`, 422 `weak_password`, `unknown_timezone`, 429 `too_many_tries` |
| `POST /api/account/sign-in` | `password` | 204, signed in | 401 `wrong_password`, 429 |
| `POST /api/account/sign-out` | | 204 | |
| `GET`, `PATCH /api/account` | `timezone` | `{"timezone": "Asia/Riyadh"}` | 422 |
| `POST /api/account/password` | `current`, `new` | 204, other devices signed out | 401, 422, 429 |

**Rules**

- **One account:** the `account` table has a primary key that must equal 1, so the database itself refuses a second account.
- **Passwords:** at least 10 characters and at most 1,000. Normalise to Unicode NFC before hashing, because phones and computers encode some letters differently. Hash with Argon2id at the library's defaults, off the event loop.
- **Setup code:** the first 40 bits of `HMAC-SHA256(SECRET_KEY, b"setup-code")` in base32, written `ABCD-EFGH`. It needs no storage, and stops working once an account exists. Accept it in any letter case, with or without the dash. On start, if there's no account, log `Setup code: ABCD-EFGH`.
- **Sign-ins:** a random 32-byte token in the cookie `megoo_session`, which is `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` when the request came over https. The database holds only its SHA-256. It ends after 90 days without use. Update "last used" at most once an hour.
- **Slowing down guesses:** counted per client address, over sign-in, setup code and current password together. After 5 wrong tries in a row, wait 30 seconds, doubling with each further wrong try, up to 15 minutes. Answer 429 with `Retry-After` and "Too many tries. Try again in 30 seconds." without checking the password. A correct one resets the count. It is kept in memory in `throttle.py`: `Throttle(clock)` with `check(address)`, `failed(address)`, `succeeded(address)`.
- **Protected by default:** every route under `/api` needs sign-in, except health, status, setup, sign-in and sign-out.

- [ ] **Step 1: Write the failing tests**

```python
PASSWORD = "correct horse battery"

async def test_setup_creates_the_account_and_signs_in(client): ...      # status: setup -> signed_in
async def test_setup_needs_the_code(client): ...                        # 403 wrong_code, status still "setup"
async def test_code_is_accepted_in_lower_case_without_the_dash(client): ...
async def test_setup_twice_at_once_makes_one_account(app):
    codes = sorted(r.status_code for r in await asyncio.gather(set_up(first), set_up(second)))
    assert codes == [201, 409]

@pytest.mark.parametrize("typed_at_setup, typed_later", [
    ("كلمة مرور طويلة", "كلمة مرور طويلة"),
    ("cafe\u0301 au lait", "caf\u00e9 au lait"),
    ("  spaces stay  ", "  spaces stay  "),
    ("x" * 1000, "x" * 1000),
])
async def test_password_matches_on_another_device(client, typed_at_setup, typed_later): ...  # 204

@pytest.mark.parametrize("password", ["short", "x" * 1001])
async def test_unusable_passwords_are_refused(client, password): ...    # 422 weak_password

async def test_wrong_password(client): ...                              # 401, no cookie
async def test_guessing_slows_down(client, clock):
    for _ in range(5): assert (await sign_in("nope nope nope")).status_code == 401
    r = await sign_in(PASSWORD)
    assert (r.status_code, r.headers["retry-after"]) == (429, "30")
    clock.advance(31); assert (await sign_in("nope nope nope")).status_code == 401
    assert (await sign_in(PASSWORD)).headers["retry-after"] == "60"
    clock.advance(61); assert (await sign_in(PASSWORD)).status_code == 204

async def test_sign_out_ends_the_sign_in_on_the_server(client): ...     # the old cookie gets 401
async def test_sign_in_ends_after_90_days_unused(client, clock): ...    # day 89 works and extends, then +91 is 401
async def test_changing_the_password_signs_out_other_devices(client, other_client): ...
async def test_cookie_is_secure_only_over_https(client): ...            # X-Forwarded-Proto: https -> Secure
async def test_database_holds_no_usable_token(client, db): ...          # cookie value in no column
async def test_every_other_route_needs_sign_in(app, client):
    open_routes = {"/api/health", "/api/account/status", "/api/account/setup",
                   "/api/account/sign-in", "/api/account/sign-out"}
    # for every method of every other /api route, including one added by the test: 401 signed_out
async def test_unknown_timezone_is_refused(client): ...                 # 422 unknown_timezone
async def test_nothing_secret_is_logged(client, caplog): ...            # password, token; only the setup code line
```

In `tests/test_cli.py`: `setup-code` prints the code, or "This installation already has an account."; `reset-password` asks twice, refuses two different entries, changes the password and ends every sign-in.

- [ ] **Step 2: Run them and see them fail** with the command from Task 1. Expected: FAIL, because `app.account` doesn't exist.
- [ ] **Step 3: Implement.** The guard belongs on one router that holds everything else, so a new route can't be left open by mistake. `python -m app.cli reset-password` reads the password with `getpass`, never as an argument.
- [ ] **Step 4: Run the tests again.** Expected: all pass, including Task 1's.
- [ ] **Step 5: Update `docs/PRD.md` section 4.1:** there is no username, and the account's time zone comes from the browser at setup.
- [ ] **Step 6: Commit** with the message `Add the account: setup, sign-in, password and time zone`.

---

### Task 3: Look, layout and navigation

**Files:** `frontend/` except the account screens, manifest, icons and service worker; `frontend-tests` in `compose.test.yaml`

**Interfaces:**
- Produces:
  - `NAVIGATION: {href: string; label: string; icon: LucideIcon}[]` in `navigation.ts`
  - `<AppNav />`, `<Logo size />`, `<EmptyState icon title>{children}</EmptyState>`, `<ThemeChoice />`
  - Tailwind colours `background`, `card`, `foreground`, `muted-foreground`, `primary`, `highlight`, `attention`, `attention-surface`, `border`, `input`, each with a `-foreground` where text sits on it

Start with `create-next-app` (TypeScript, App Router, `src/`, Tailwind, ESLint, pnpm) and `shadcn init --base radix`. Set `output: "standalone"` and switch off Next.js telemetry in the images. Replace every generated colour with these:

| Colour | Light | Dark |
|---|---|---|
| `background` / `card` | `#F4F7F7` / `#FFFFFF` | `#0C1C20` / `#13292E` |
| `foreground` / `muted-foreground` | `#102A30` / `#54696E` | `#E6F0F0` / `#9DB3B6` |
| `primary` / its text | `#0B4550` / `#FFFFFF` | `#FFB71B` / `#102A30` |
| `highlight` / its text | `#FFD166` / `#102A30` | `#FFB71B` / `#102A30` |
| `attention` / its text | `#B53A1E` / `#FFFFFF` | `#FF8F75` / `#102A30` |
| `attention-surface` / its text | `#FCEBE5` / `#5E1E10` | `#3A1E1A` / `#FFD9CF` |
| `border` / `input` | `#D8E1E2` / `#7C9095` | `#35565D` / `#5F7F87` |

shadcn's `destructive` uses `attention`.

**Layout**

- Set Tailwind's `sm` to 600 px (`--breakpoint-sm: 37.5rem`) and keep `lg` at 1024 px.
- `<AppNav />` is drawn once and changes shape with CSS only. Folding the phone must not rebuild the page, or typed text would be lost.
- The bottom tabs stay clear of the phone's home bar (`env(safe-area-inset-bottom)`, with `viewportFit: "cover"`).
- In the narrow icon menu, each icon keeps its label for screen readers and shows it on hover and focus.
- The first thing the Tab key reaches is a "Skip to content" link.

**Empty screens**

| Screen | Title | Text |
|---|---|---|
| Changes | No changes yet | When a page you're watching changes, it shows up here. |
| Watches | Nothing to watch yet | Pages you're watching will be listed here. |
| Logins | No saved logins | Sign in to a site once, and your watches can use it. |

There's no button on them until the feature behind it exists.

- [ ] **Step 1: Write the failing tests** (Vitest and Testing Library)

```ts
test("navigation has the four places in order")            // labels and hrefs: /, /watches, /logins, /settings
test("the current place is marked", …)                     // aria-current="page" on /watches, and on /watches/12
test("home is only marked on the home page", …)            // not on /watches
test("the empty screen says what belongs there", …)
test("theme choice offers Device, Light and Dark", …)      // choosing Dark puts class "dark" on <html>
// reads globals.css, so a colour changed later is checked too
test.each(textPairs)("%s on %s is readable in %s mode", …) // contrast >= 4.5 for text, >= 3 for input borders
```

- [ ] **Step 2: Run them and see them fail.** Run: `docker compose -p megoo-test-frontend -f compose.test.yaml run --rm --build frontend-tests`. Expected: FAIL, because the components don't exist.
- [ ] **Step 3: Implement**, following `docs/design/screens.html`. The font comes from `next/font/google`, which downloads it while building.
- [ ] **Step 4: Run the tests, `eslint` and `tsc --noEmit`.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Add app layout, navigation and colours`.

---

### Task 4: The whole stack

**Files:** `compose.yaml`, `compose.dev.yaml`, `caddy/Caddyfile`, `.env.example`, `Makefile`, `README.md`, `scripts/*`, `e2e/`, and `e2e` in `compose.test.yaml`

**Interfaces:**
- Consumes: both images, and `python -m app.cli setup-code`.
- Produces: the `make` commands below, and Playwright projects named `flows`, `280`, `344`, `390`, `720`, `1280` and `api-down`. The end-to-end tests run on Caddy's own network (`network_mode: service:caddy`), so `http://localhost` counts as a secure address. They can also use `http://caddy`, which doesn't.

**How the end-to-end tests are arranged**

- In the test stack only, the database also joins Caddy's network. `e2e/tests/database.ts` has `reset()` and `endSignIns()`, which use it directly.
- The project `flows` runs first, one test at a time at 390 px, because its tests change the account. The five size projects follow, side by side. They share one signed-in state and change nothing.
- The project `api-down` runs last: `scripts/test.sh` stops `api` before starting it.

`.env.example` documents every setting:

| Setting | Default | Meaning |
|---|---|---|
| `SITE_ADDRESS` | `:80` | A domain name turns on https. `:80` is plain http, for a home network or behind another proxy |
| `HTTP_PORT`, `HTTPS_PORT` | `80`, `443` | Ports on this computer |
| `TRUSTED_PROXIES` | `127.0.0.1/32` | The address of a proxy in front of this one, if there is one |
| `POSTGRES_PASSWORD`, `SECRET_KEY` | made by `make setup` | |

| Command | Does |
|---|---|
| `make setup` | Runs `scripts/setup.sh`: creates `.env` readable only by its owner, and fills in missing secrets. It never changes a value that's already there |
| `make up` | Builds and starts everything, waits until it's healthy, then prints the address and, on a new installation, the setup code |
| `make down`, `make logs` | Stops (keeping data) and follows |
| `make dev` | Live reload for both parts, on port 8080, with its own database |
| `make test`, `make lint` | Backend, frontend, setup script, test site and end-to-end tests at the same time; all code checks |
| `make migrate`, `make migration name=…` | Applies or creates migrations |
| `make reset-password` | Asks for a new password |

**Caddy**

- `/api/*` goes to `api:8000`, and everything else to `frontend:3000`.
- Set `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and `Referrer-Policy: same-origin`. Remove `Server`.
- Its data volume is kept, because it holds the https certificates.

PostgreSQL 18 keeps its data under `/var/lib/postgresql`, so mount the volume there, not at `/var/lib/postgresql/data`.

- [ ] **Step 1: Write the failing tests**

`scripts/test-setup.sh`, in a temporary folder:

```bash
# first run:  .env exists, mode 600, SECRET_KEY and POSTGRES_PASSWORD at least 32 characters
# second run: .env is byte for byte the same
# .env with SITE_ADDRESS=example.com and no SECRET_KEY: the address stays and a key is added
```

`e2e/tests/stack.spec.ts`:

```ts
test("one address serves the app and the API")        // GET / is HTML, GET /api/health is {"status":"ok"}
test("an unknown API address is answered by the API") // /api/nothing gives JSON with code "not_found"
test("only Caddy publishes ports")                    // read from `docker compose config --format json`, by scripts/test.sh
test("security headers are set")
```

- [ ] **Step 2: Run `make test` and see the new ones fail.** Expected: FAIL, because there's no stack yet.
- [ ] **Step 3: Implement.** `scripts/test.sh` starts each group in its own Compose project, waits for all of them, prints each result and fails if any failed. The end-to-end stack uses fixed test secrets and publishes no ports.
- [ ] **Step 4: Run `make test`.** Expected: every group passes.
- [ ] **Step 5: Try it as a new user.** Run `HTTP_PORT=8088 make setup up`, open the printed address with `curl`, run `make up` again, and check that the setup code and `.env` are unchanged. Then run `make down`.
- [ ] **Step 6: Write `README.md`:** what it is, what you need, `make setup` and `make up`, running at home or on a server, updating, and forgotten passwords. No more than one screen each.
- [ ] **Step 7: Commit** with the message `Run everything with Docker Compose, Caddy and make`.

---

### Task 5: Setup, sign-in and settings screens

**Files:** `src/app/(account)/*`, `src/app/(app)/layout.tsx`, `(app)/settings/*`, `src/lib/api.ts`, `server-api.ts`, `src/app/error.tsx`, `e2e/tests/account.spec.ts`, `layout.spec.ts`, `api-down.spec.ts`

**Interfaces:**
- Consumes: the routes from Task 2, and the components from Task 3.
- Produces:
  - `api<T>(path: string, options?: {method?: string; body?: unknown}): Promise<T>` for the browser. It throws `ApiError {status, code, message}`. On `signed_out` it goes to `/sign-in?next=<current page>`
  - `accountState(): Promise<"setup" | "signed_out" | "signed_in">` for the server, passing on the visitor's cookie to `http://api:8000`

**Rules**

- The layouts check `accountState()`: no account leads to `/setup`, signed out leads to `/sign-in`, and signed in leads away from both.
- `next` is followed only if it starts with `/` and not with `//` or `/\`. Anything else goes home.
- **Setup:** setup code, password, and a note that the code is in the output of `make up` and `make logs`. The time zone is taken from the browser. One line says that you're responsible for respecting the terms of the sites you watch.
- **Password fields** have a show/hide button, the right `autocomplete` value, and a hidden username `megoo` so that password managers save them properly.
- Buttons are disabled while a form is being sent. Errors appear next to the form and are read out by screen readers.
- **Settings:** appearance, time zone, change password, sign out.
- If the API doesn't answer, `error.tsx` says "The server isn't answering." with a "Try again" button.

- [ ] **Step 1: Write the failing tests** (Playwright). Those in `account.spec.ts` run in `flows` and call `reset()` first

```ts
test("a new installation leads to setup, and setup leads home")
test("a wrong setup code says so and keeps the password typed")
test("signing out and in again")
test("after the sign-in ends, the next action leads to sign-in and back")   // on /settings; end it through the database
test("next can't lead to another site")                                     // //evil.example, /\evil.example, https://…
test("works over plain http from another device")                           // the whole flow on http://caddy
test("changing the password signs out the other browser")
test("says when the server isn't answering")                                // in api-down.spec.ts
test("folding keeps what was typed")                                        // 720 -> 280 with half a password typed

// layout.spec.ts: every screen, in all five sizes, in light and dark
test("nothing scrolls sideways")          // documentElement.scrollWidth <= innerWidth
test("touch targets are at least 44 px")  // every visible button, link and input; links inside text are exempt
test("no accessibility problems")         // @axe-core/playwright, WCAG 2 A and AA
test("reachable by keyboard")             // Tab reaches every control, and focus is visible
```

- [ ] **Step 2: Run `make test` and see them fail.** Expected: FAIL, because `/setup` doesn't exist.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `make test`.** Expected: every group passes.
- [ ] **Step 5: Look at every screen** at 280, 720 and 1280 px in light and dark, next to `docs/design/screens.html`. Fix what looks wrong: tests can't see ugliness.
- [ ] **Step 6: Commit** with the message `Add setup, sign-in and settings screens`.

---

### Task 6: Installable app

**Files:** `src/app/manifest.ts`, `public/sw.js`, `public/offline.html`, `public/icons/*`, `scripts/icons.mjs`, `next.config.ts`, `e2e/tests/install.spec.ts`

**Interfaces:**
- Consumes: `docs/design/logo.svg`, and the layout from Task 3.
- Produces: `/sw.js`, to which milestone 4 adds push messages, and `/icons/badge-96.png`, which they use.

| File | Content |
|---|---|
| `icon-192.png`, `icon-512.png` | The logo as designed, with rounded corners |
| `maskable-512.png` | Colour to every edge, with the M at 82% size so that round icons don't cut it off |
| `apple-180.png` | Colour to every edge. iPhones round the corners themselves |
| `badge-96.png` | The M in white on transparent |

**Rules**

- `scripts/icons.mjs` makes the icons with `sharp`. The PNG files are committed.
- The manifest has `id` and `start_url` `/`, `name` "MegooChangeDetector", `short_name` "Megoo", `display` "standalone" and `background_color` `#F4F7F7`. It has no `orientation`. The theme colour follows light and dark mode through `viewport`.
- The service worker stores only `/offline.html`. It answers a page visit from the network, and with that file when the network fails. It never stores pages or API answers. `/sw.js` is sent with `Cache-Control: no-cache`.
- `offline.html` needs no other file. It says "You're offline" and "Megoo needs a connection to show your changes.", has a "Try again" button, and reloads by itself when the connection returns.

- [ ] **Step 1: Write the failing tests**

```ts
test("the manifest has what phones need")      // the values above; every icon exists at its stated size; no orientation
test("offline, the app says so")               // context.setOffline(true), reload, see "You're offline"
test("coming back online returns to the page")
test("no page content is stored")              // after visiting every screen, the caches hold only /offline.html
test("over plain http the app works without a service worker") // http://caddy: no errors in the console
```

- [ ] **Step 2: Run `make test` and see them fail.** Expected: FAIL, because there's no manifest.
- [ ] **Step 3: Implement**, and look at each icon at its real size and cut to a circle.
- [ ] **Step 4: Run `make test` and `make lint`.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Make the app installable`.

---

## After this plan

- **Milestone 3 (Watching)** adds the checker and browser containers, live updates, watches, picking areas by hand, schedule and history. It gets its own plan.
- Not in this plan, on purpose: `make backup` and `make restore` (milestone 8), push and Telegram (milestone 4), and the key that encrypts saved passwords (milestone 4, when there is first something to encrypt). `make setup` fills in missing settings, so existing installations will get that key when they update.
