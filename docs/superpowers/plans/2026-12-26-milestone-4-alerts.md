# Milestone 4: Alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a watched page changes, or can't be checked any more, the user hears about it on their phone or in Telegram.

**Architecture:** Whoever saves a change or a serious problem also saves an alert in the same transaction, with one delivery per channel. The checker sends deliveries in a lane of its own, so that they never wait for pages, and tries again for up to an hour. It also listens to the Telegram bot, because that works without a public address.

**Tech Stack:** As in milestone 3, plus `pywebpush` 2.5 and `cryptography`. Telegram is called directly with `httpx2`; no bot library.

**Spec:** `docs/PRD.md` (sections 4.9, 4.10 and 6), "Alerts" in `docs/design/screens.html`

## Global Constraints

- The Global Constraints of the milestone 2 and 3 plans still apply.
- Two channels: app push and Telegram. Each can be switched on or off for the whole app, and overridden per watch.
- Push needs a secure address. Without one, the app says why and points to Telegram.
- The Telegram token and the private push key are encrypted in the database. The key for that is `ENCRYPTION_KEY` in `.env`.
- The Telegram token is part of every address the app calls there. It must not appear in logs, errors or API answers. `httpx2` logs addresses at level INFO, so its logger is set to WARNING.
- The bot answers only the linked chat, and tells others nothing about the app.
- Never put the user's email address in a push message's sender field (`sub`). Use the app's own address.
- A failed alert is tried again for an hour, and then marked "not delivered".
- Alert texts are shown as text. Escape them for Telegram's HTML.

## Review Focus

1. **The phone was off for a night.** The alerts arrive when it's back. (Task 3: push services discard messages at once unless a time to live is given)
2. **The checker is stopped while sending.** The alert still arrives, and the phone doesn't show it twice. (Tasks 2 and 3)
3. **The user blocks the bot, deletes it, or takes back the permission for notifications.** The app says so on the home screen, instead of going quiet. (Tasks 2 to 5)
4. **A stranger finds the bot and writes to it.** Nothing is linked, and the stranger learns nothing. (Task 4)
5. **The watched text contains `<b>`, `&`, emoji, Arabic, or is very long.** The alert is sent, reads correctly, and isn't cut in the middle of a character. (Tasks 3 and 4)

## File Structure

```
backend/app/
  vault.py                  encrypting stored secrets
  alerts/  models.py  service.py   when to alert, and whom
           sending.py              deliveries: send, retry, give up
           push.py  telegram.py    the two channels
           bot.py                  what the user does in Telegram
           routes.py  schemas.py
frontend/src/app/(app)/settings/alerts/   push.tsx  telegram.tsx  devices.tsx
frontend/src/lib/push.ts                  subscribing, and what this device can do
frontend/public/sw.js                     showing and opening alerts
testsite/testsite/telegram.py  push.py    pretend services
```

---

### Task 1: The vault, and open points from milestone 3

**Files:** `backend/app/vault.py`, `scripts/setup.sh`, `.env.example`, `compose*.yaml`, `e2e/test.env`; `backend/app/{events,checks/clean_up,watches/schedule}.py`; tests

**Interfaces:**
- Produces: `seal(secret: str) -> bytes` and `unseal(sealed: bytes) -> str`, which raises `VaultError`. AES-256-GCM with a fresh nonce, a key derived from `ENCRYPTION_KEY` with HKDF-SHA256, and a version byte in front.

- [ ] **Step 1: Write the failing tests**

| Test | Expected |
|---|---|
| Sealing twice | Different bytes, both open to the same secret |
| One changed byte, or another key | `VaultError`, whose message contains neither the secret nor the key |
| `setup.sh` on a milestone 3 `.env` | Adds `ENCRYPTION_KEY`, changes nothing else |
| `test_a_full_screen_does_not_affect_the_others` (events): one screen with 100 waiting messages, one empty | Only the full one gets "everything" |
| `test_clean_up_ignores_what_is_not_a_picture`: a folder and a text file next to the pictures | Both still there, the lost pictures gone |
| `test_next_check`: 02:30 on the night the clocks go forward | 03:00, the first moment that exists |

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend setup`.
- [ ] **Step 3: Implement.** Also: get the message inside the timeout and send it outside in `events.py`; give the pictures migration a downgrade that works; stop giving `SECRET_KEY` to the checker (make it optional in `Settings`, required in `create_app`); show `data-elements` only when the page has `data-testing` on `<html>`, which the tests set.
- [ ] **Step 4: Run `make test`.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Add a vault for stored secrets, and close open points`.

---

### Task 2: When to alert, and trying again

**Files:** `backend/app/alerts/{models,service,sending,routes,schemas}.py`, `backend/app/checks/run.py`, `backend/app/checker.py`, `backend/app/jobs/queue.py`, `backend/app/{account,watches}/*`, one migration, tests

**Interfaces:**
- Produces:
  - `Alert`: `id: UUID`, `kind: "change" | "problem"`, `watch_id`, `change_id: UUID | None`, `problem_since: datetime | None`, `title: str`, `body: str`, `path: str` (such as `/changes/…`), `created_at`
  - `Delivery`: `alert_id`, `channel: "push" | "telegram"`, `state: "waiting" | "sent" | "failed"`, `tries: int`, `reason: str | None`
  - `alert_about_change(db, watch, change, now)` and `alert_about_problem(db, watch, now)`, called in the transaction that saves them
  - `Channel` protocol, implemented by tasks 3 and 4: `async def is_ready(db) -> bool`; `async def send(alert: Alert) -> None`, which raises `TryLater(after: timedelta | None)` or `GaveUp(reason: str)`
  - `take(db, now, kinds: Collection[str])`: lanes. Pages: `check`, `preview`, `clean_up`, 2 at a time. Alerts: `deliver`, 4 at a time

**Rules**

- A change gets one alert. A problem gets one when it reaches 3 failed checks in a row, and none again until it has been solved (unique on watch and `problem_since`).
- `title` is the watch's name. `body` is the change's description, or the problem's title and advice.
- A delivery is made for each channel that is ready and on for this watch: the watch's own choice (`push`, `telegram`: `true`, `false` or `null` for "as in Settings"), or else the account's (`push_on`, `telegram_on`, both on at first).
- Tries after a failure: 30 s, 1, 2, 5, 10, 15, 15 minutes. If a service says how long to wait, wait at least that long. One hour after the alert was made: `failed`.
- `GaveUp` ends a delivery at once and stores its reason as the channel's problem. A later success clears it.
- The account gets `app_address`. It's filled with the browser's own address when the user turns on a channel, and can be changed in Settings. Links in alerts start with it.
- An alert is sent at least once. The alert's `id` goes along, so that a phone replaces a repeated one instead of showing it twice.

| Route | Does |
|---|---|
| `GET /api/alerts/channels` | For each channel: `ready`, `on`, and `problem` in words or null |
| `PATCH /api/account` | Also `push_on`, `telegram_on`, `app_address` |
| `PATCH /api/watches/{id}` | Also `push`, `telegram` |
| `GET /api/changes` | Each change also has `delivery`: `none`, `waiting`, `sent` or `failed` (failed only if every channel failed) |

- [ ] **Step 1: Write the failing tests** with two pretend channels

```python
async def test_a_change_makes_one_alert_with_a_delivery_per_channel(...): ...
async def test_no_alert_when_the_change_is_not_saved(...): ...              # the watch was edited meanwhile
async def test_a_problem_alerts_once_after_three_failures(...): ...        # failures 1 to 6: one alert, at the third
async def test_a_solved_problem_that_comes_back_alerts_again(...): ...
@pytest.mark.parametrize("account, watch, expected", [
    (True, None, True), (False, None, False), (True, False, False), (False, True, True),
])
async def test_a_watch_can_differ_from_the_settings(...): ...
async def test_tries_again_with_growing_pauses_for_an_hour(...): ...       # 0:30, 1:30, 3:30, 8:30, 18:30, 33:30, 48:30, then failed
async def test_waits_as_long_as_the_service_asks(...): ...
async def test_giving_up_is_shown_as_the_channels_problem_until_it_works_again(...): ...
async def test_one_channel_failing_does_not_stop_the_other(...): ...
async def test_alerts_do_not_wait_for_pages(...): ...                      # two checks that take forever, the alert is sent at once
async def test_a_checker_that_stops_while_sending(...): ...                # sent again by the next one, with the same id
async def test_deleting_a_watch_removes_its_waiting_alerts(...): ...
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again, and `pages`.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Decide when to alert, and keep trying to deliver`.

---

### Task 3: App push

**Files:** `backend/app/alerts/push.py`, one migration, `testsite/testsite/push.py`, tests

**Interfaces:**
- Consumes: `Channel`, `Alert`, `seal`.
- Produces: `Push(sessions, clock) -> Channel`; `PushDevice`: `id`, `endpoint` (unique), `p256dh`, `auth`, `name`, `sign_in: bytes` (the hash of the sign-in that added it), `created_at`, `last_sent_at`
- Test site: `POST /push/{id}` keeps what it's sent; `POST /control/push {"id", "status", "retry_after"}`; `GET /control/push/{id}`

| Route | Does |
|---|---|
| `GET /api/push/key` | The public key. Both keys are made at the first call |
| `POST /api/push/devices` | `{"endpoint", "p256dh", "auth", "name"}`. The same endpoint again updates it |
| `GET /api/push/devices` | `id`, `name`, `created_at`, `last_sent_at`, and `this_one` (added by this sign-in). Never the endpoint |
| `POST /api/push/devices/{id}/test`, `DELETE …/{id}` | Send a test; remove |

**Rules**

- An alert goes to every device, and counts as sent when at least one push service accepted it.
- Message: JSON with `id`, `title`, `body`, `path`, at most 3,000 bytes. Shorten `body` between whole characters (not inside an emoji), ending in "…".
- `ttl` 86,400 seconds (the default, 0, throws it away when the phone is off), `Urgency: high`, `Topic`: the first 32 characters of the alert's id without dashes, `timeout` 10 seconds.
- `sub` is `app_address`.
- 404 and 410: remove the device. If none is left: `GaveUp("No device receives alerts any more. Turn them on again in Settings.")`. 429 and 5xx: `TryLater`. 400, 401 and 403: `GaveUp`, and log the status without the endpoint.
- An endpoint must be `https`, and is refused otherwise. The setting `PUSH_ALLOW_HTTP` exists only for tests.
- Signing out removes this device. Changing or resetting the password removes the devices of every sign-in that it ends. A sign-in that ends after 90 days does not: someone who only reads alerts would otherwise stop getting them without noticing.

- [ ] **Step 1: Write the failing tests:** the message decrypts with the device's own key (`http_ece`) and has the four fields; headers as above, and `sub` isn't an email address; each status above; two devices of which one is gone; 5,000 emoji fit into 3,000 bytes and are valid; signing out, changing the password, 91 days without use; the private key in the database can't be read without `ENCRYPTION_KEY`; endpoints never appear in logs or answers; `http://` is refused.
- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement** with `webpush_async`.
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Send alerts to devices`.

---

### Task 4: Telegram

**Files:** `backend/app/alerts/{telegram,bot}.py`, `backend/app/checker.py`, one migration, `testsite/testsite/telegram.py`, tests

**Interfaces:**
- Consumes: `Channel`, `Alert`, `seal`, `pause` and `resume` of watches.
- Produces: `Telegram(sessions, clock, address) -> Channel`; `Bot(...).run()`, which the checker runs beside its jobs. The setting `TELEGRAM_ADDRESS` defaults to `https://api.telegram.org`
- Test site: `/telegram/bot{token}/{method}` keeps calls and answers like Telegram; `/control/telegram` adds updates, sets the next answer, and lists calls

**Linking**

1. The user pastes the token. The app calls `getMe`, stores the token sealed, and shows the bot's name. A wrong token: "Telegram doesn't know this token."
2. The app shows a link `https://t.me/<bot>?start=<code>`, with a random code that works for 15 minutes.
3. The user opens it and taps Start. The bot receives `/start <code>` in a private chat, and the app shows: "Is this you? <name> (@username)".
4. **Yes** links the chat, and the bot writes "Connected. Alerts from Megoo will arrive here." **No** throws it away and makes a new code.

Any other message, from anyone, gets no answer and is only logged as "ignored", without its text or sender.

| Route | Does |
|---|---|
| `PUT /api/telegram` `{"token"}`, `DELETE /api/telegram` | Set up; forget the token and the chat |
| `GET /api/telegram` | `state`: `off`, `waiting`, `asking` or `linked`; `bot`; `link`; `who`. Never the token |
| `POST /api/telegram/confirm` `{"yes": bool}`, `POST /api/telegram/test` | |

**Rules**

- **Listening:** `getUpdates` with `timeout` 50 and `allowed_updates` `["message", "callback_query"]`. A lock in the database (`pg_try_advisory_lock`) makes sure that only one checker listens. The place in the list of updates is saved after each batch.
- **Messages:** `sendMessage` with `parse_mode` HTML and link previews off. The title is bold, everything is escaped, and the text is at most 4,000 characters.
- **Buttons:** changes: **Open page** (the watch's address) and **Pause**. Problems: **See the watch** (`app_address` and `path`). Telegram refuses some addresses, such as local ones. If it answers 400 about a button, send again with the addresses as text and without those buttons.
- **Pause** sends `p:<watch id>`. The bot pauses the watch, answers "Paused", and changes the button to **Resume** (`r:<watch id>`). Both only work in the linked chat.
- 429: `TryLater(retry_after)`. 401: `GaveUp("Telegram doesn't accept the bot's token any more.")`. 403: `GaveUp("The bot can't write to you. Unblock it in Telegram.")`. 5xx and no answer: `TryLater`.
- 409 while listening means that something else uses the bot: show "This bot is used by another program. Make a new one for Megoo." and try again every 5 minutes.

- [ ] **Step 1: Write the failing tests:** linking from start to end; a wrong, an old and a missing code; a group chat; a stranger writing before and after linking (nothing is sent to them, nothing changes); Pause and Resume, also from another chat; `<b>&"` , emoji and Arabic arrive as written; 10,000 characters are shortened between whole characters; the refused button; each status above; two checkers, one listener; updates aren't handled twice after a restart; the token appears in no log at level DEBUG, no error and no answer.
- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Send alerts to Telegram, and listen to the bot`.

---

### Task 5: Turning alerts on, and showing them

**Files:** `frontend/public/sw.js`, `frontend/src/lib/push.ts`, `frontend/src/app/(app)/settings/alerts/*`, `components/watch-form.tsx`, `(changes)/*`, `e2e/tests/alerts.spec.ts`; an `alerts` group in `scripts/test.sh`

**Interfaces:**
- Consumes: all routes above.
- Produces: `pushSupport(): "ready" | "insecure" | "install-first" | "blocked" | "unsupported"` in `push.ts`

**Service worker**

- `push`: always show a notification (Apple withdraws the permission otherwise), with `tag` set to the alert's id, the icon `/icons/icon-192.png` and the badge `/icons/badge-96.png`.
- `notificationclick`: go to `path` in a window of the app that's already open, or open one.
- `pushsubscriptionchange`: subscribe again and tell the API.
- Change `offline-1` only if `offline.html` changes.

**Settings, "Alerts"**

| Situation | What it says |
|---|---|
| Ready | A **Turn on for this device** button. The browser asks for permission only after it's tapped |
| `insecure` | "Alerts on this device need a secure address (https). Telegram works without one." |
| `install-first` (iPhone or iPad, not installed) | "On an iPhone, first add Megoo to the Home Screen:" and the steps: tap Share, tap "Add to Home Screen", open Megoo from there |
| `blocked` | "Notifications are blocked for this site. Allow them in your browser's settings." |
| On | Devices by name, such as "Chrome on Android", with **Send test** and **Remove** |

Telegram: the steps from task 4 one at a time, starting with how to make a bot (open @BotFather, send `/newbot`, copy the token). When it's linked: the name, **Send test** and **Disconnect**. Then one switch per channel, and "Address of this app".

**Elsewhere**

- **Home:** if no channel is ready: "Alerts are off. Turn them on to hear about changes when Megoo is closed." with **Turn on** and **Not now** (remembered on this device). A channel's problem is shown on top in red, with a link to Settings.
- **A change that wasn't delivered** says "Not delivered" next to its time.
- **More options** of a watch: "App alerts" and "Telegram", each "As in Settings", "On" or "Off".
- Opening the app sends the current subscription again if there is one, so that signing in again on a device brings its alerts back.

- [ ] **Step 1: Write the failing tests**

Vitest for `pushSupport` and the names of devices.

The test browser can't subscribe with a real push service, so the tests replace `PushManager.subscribe` with keys they made themselves and an endpoint on the test site. They decrypt what arrives there, and hand it to the service worker with the DevTools command `ServiceWorker.deliverPushMessage`. This needs `channel: "chromium"`; the default test browser refuses notifications.

```ts
test("turn on alerts, and a change arrives on the phone")       // up to getNotifications(): title, body, tag
test("tapping an alert opens the change, in the open window")
test("the same alert twice shows once")
test("send a test, remove the device, sign out")
test("over plain http it explains why, and offers Telegram")    // http://caddy
test("an iPhone is told to install the app first")              // with an iPhone's user agent
test("connect Telegram from start to end, and get a change there")
test("a channel's problem and an undelivered change show up on the home screen")
test("one watch can be quiet")
```

Also `checkScreen` for Settings in every state of both channels.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh frontend e2e_alerts`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `make test`.** Expected: every group passes.
- [ ] **Step 5: Look at the new screens** at 280, 720 and 1280 px in light and dark.
- [ ] **Step 6: Commit** with the message `Turn on alerts, and show them`.

---

### Task 6: Try it for real, and update the documents

**Needs from the product owner:** a phone, a Telegram bot, and for push an https address (a domain, or a tunnel they choose). They type the token into the app themselves; never ask for it.

- [ ] **Step 1: Telegram:** connect a real bot, get a change and a problem, pause and resume a watch from the chat, block the bot and see the message on the home screen.
- [ ] **Step 2: Push:** on Android, and on an iPhone if there is one: turn on, get a change with the app closed, tap it, switch the phone off for 10 minutes and make a change meanwhile.
- [ ] **Step 3: Record what was tried** and what wasn't in `docs/findings/milestone-4.md`, without names, tokens or addresses.
- [ ] **Step 4: Update `README.md`** (alerts, and that push needs https) and `docs/PRD.md` (4.9: linking with a code; signing out ends a device's alerts; the times between tries).
- [ ] **Step 5: Run `make test` and `make lint`.** Expected: all pass.
- [ ] **Step 6: Commit** with the message `Milestone 4: try alerts for real, and update the documents`.

---

## After this plan

**Milestone 5 (Logins)** starts with the checks that were skipped in milestone 1: a real login site for 24 hours, and the login browser on a real phone. It adds the third kind of alert, "sign-in needed", and stores sessions and passwords with the vault. It gets its own plan.
