# Change Detector: product requirements

| | |
|---|---|
| Status | Approved |
| Date | 26 December 2026 |
| Covers | Version 1 |
| Design files | [Screens](design/screens.html), [logo](design/logo.svg) |

Items marked **(proposed)** are the author's calls, made to fill gaps. Everything else was agreed with the product owner.

## 1. What this is and why

Change Detector watches web pages for one person and tells them when something they care about changes. It takes its idea from [changedetection.io](https://github.com/dgtlmoon/changedetection.io) and is a fresh build, not a fork.

**The main reason it exists is pages behind a login.** changedetection.io doesn't keep a login session between checks. People paste in a cookie that later expires, or replay the login steps on every check. Requests for a fix ([#1836](https://github.com/dgtlmoon/changedetection.io/issues/1836), [#3690](https://github.com/dgtlmoon/changedetection.io/issues/3690)) are still open.

Change Detector improves on it in four ways:

1. **Saved logins.** You sign in once in a real browser inside the app. Every check reuses that session.
2. **Cloudflare handling.** When Cloudflare blocks a check, the app tries to get past it with FlareSolverr.
3. **AI from the first step.** You describe what matters in your own words. AI finds it on the page, filters out noise and writes the alert.
4. **An interface built around what changed**, which works on a desktop, a phone and a folded Galaxy Fold.

changedetection.io already offers AI rules and summaries, so having AI isn't the difference. The difference is that setup starts with AI, and that every decision it makes is visible and can be corrected.

## 2. Goals, non-goals and failures to avoid

### Goals

- Monitor pages behind a login without signing in for every check.
- Never mistake a signed-out page, a block or a loading error for a change.
- Set up a watch without writing a selector.
- Send alerts that make sense without opening the app.
- Make every screen fully usable at 280 pixels wide.
- Run on one machine with one command, either at home or on a rented server.

### Not in version 1

| Later | Not planned |
|---|---|
| Price and stock tracking with graphs | Teams, roles and sign-ups |
| PDF monitoring | Billing, or hosting for other people |
| Typing and choosing from lists before a check | Solving every captcha |
| Browser extension | A plugin system |
| Importing from changedetection.io | Email, Slack, Discord and other alert channels |
| Public API and MCP server | |
| Per-watch proxies | |
| Generating two-step codes during automatic sign-in **(proposed)** | |

### What would make it a failure even if it works

- A signed-out or blocked page reported as a change.
- A watch that stops working without telling anyone.
- A change that AI ignored and the user can't find.
- A stored password that shows up in a log, an AI request, an alert or a screen.
- A normal setup that forces the user to learn CSS or XPath.

## 3. Words used in this document

| Word | Meaning |
|---|---|
| **Watch** | A page, what to look for on it, and how often to check |
| **Area** | A named part of the page being watched, such as "Delivery date". A watch has one or more |
| **Login** | A saved sign-in for a site, shared by any number of watches |
| **Session** | The cookies and browser storage that keep a login signed in |
| **Check** | One visit to a watch's page |
| **Change** | A difference found by a check, whether or not it caused an alert |
| **Problem** | A reason a watch can't be checked properly |

## 4. Features

### 4.1 Account

- There is one account, protected by a password. There is no username **(proposed)**. The first visit to a new installation opens a setup screen that creates it.
- The account's time zone is taken from the browser at setup and can be changed in Settings **(proposed)**. Next to it, the user chooses how times are written: 24 hours, which is the default, or AM/PM.
- Setup asks for a one-time code printed in the server log, so a stranger who finds the address first can't claim the app **(proposed)**.
- Repeated wrong passwords slow down further attempts **(proposed)**.
- A forgotten password is reset with `make reset-password` on the server **(proposed)**.

### 4.2 Saved logins

**Creating one**

1. The user enters a name and the site's sign-in address.
2. The login browser opens: a real browser running on the server, shown live inside the app. Taps, clicks, scrolling, typing and paste go through to the page. Its window matches the size of the user's screen, so sites show their mobile layout on a phone.
3. The user signs in as usual, including any code or captcha.
4. The user goes to a page that is only visible when signed in and selects **Save session**. That page becomes the login's **test page (proposed)**.
5. The app opens the test page twice in new browsers: with the saved session, and without it. The lines of text that only one of the two shows tell signed in from signed out later, in any language. If both look the same, the page isn't private, and the app asks for another one. If the session doesn't work in a new browser, the app says this site doesn't allow its session to be reused, and offers to try again.

The login browser must handle pop-up windows, dropdowns and the on-screen keyboard. "Sign in with Google" and similar are best effort, because those providers may refuse an automated browser **(proposed)**. It closes after 10 minutes without input, and only one can be open at a time **(proposed)**.

**What a session holds:** cookies, local storage, IndexedDB and session storage. Playwright saves the first three when IndexedDB is switched on. It doesn't save session storage, so the app must do that itself. Passkeys are not supported in version 1 **(proposed)**.

**Using it**

- Each check opens with the login's latest session and saves the updated session afterwards, so renewed cookies are kept.
- Nothing from a check counts until the app is sure that it was signed in: no change, no first text, no renewed session. When something is new or the site has renewed the session, the app looks at the test page to make sure. A signed-out page must never overwrite a good session **(proposed)**.
- Checks that share a login run one at a time, so two checks can't overwrite each other's renewed cookies **(proposed)**.
- Some sites end a session when the browser identity changes, and Cloudflare clearance only works with FlareSolverr's. So the app's browser uses its own identity everywhere, and FlareSolverr's only on sites where its clearance is needed. Some of those may ask to sign in again **(proposed)**.

**Noticing that a session has expired**

The test page always decides. A redirect to the sign-in address or a "not authorised" answer only makes the app look there at once, because a firewall can give the same answers to someone who is signed in. The app looks twice before it asks the user. An expired session is never recorded as a change.

**When it expires**

| Setting | What happens |
|---|---|
| **Ask me** (default) | The login's watches pause. One alert goes out, with a link that opens the login browser at the right page. After the user saves a new session, the watches resume and run a check. |
| **Sign in for me** | The app signs in with the stored username and password, checks the result on the test page, then continues. It tries once. If it meets a wrong password, a code, a captcha or anything unexpected, it switches to **Ask me** for this expiry. |

**Sign in for me** supports ordinary username and password forms, including those that ask for the two on separate pages. The app tests it when the user turns it on. After a failed attempt it doesn't try again until the user has signed in, because repeated attempts can lock an account. The password is only typed where it worked the first time, over https or at the sign-in address itself.

### 4.3 Creating a watch

One screen, as in the "New watch" design:

1. **Page:** the address.
2. **Login:** none, a saved one, or a new one. If the page looks signed out, the app suggests adding a login.
3. **What matters to you:** what the user cares about, in their own words.
4. **Found on the page:** the areas AI picked, each with a name and its current value.
5. **Start watching**, or **Pick the area myself**.

Schedule, tags, alert channels and AI options sit in a closed "More options" section with working defaults.

**How AI picks areas**

- AI chooses from the elements that are actually on the page, and from empty places in it. The app checks that each choice exists before showing it. A long page is shortened first: repeated entries are folded, and menus go before the content **(proposed)**.
- If the user describes something that isn't there yet, such as "a slot opens", AI picks the lasting part of the page around the place where it would appear. An area with nothing in it yet is allowed and shows as "Empty now" **(proposed)**.
- If AI finds nothing suitable, the app says so and opens the manual picker.

**Choosing by hand** (since milestone 9): a screen of its own shows a picture of the loaded page. The user taps on a text, a number, a list, a picture or an empty place. The element under the finger is outlined, and "larger" and "smaller" buttons adjust the selection, because precise tapping is hard on a phone. **Whole page** is always an option, and so is **drawing a box** (since milestone 11), to watch how anything on the page looks. Everything can also be found by its text. An advanced field accepts a CSS selector or XPath.

**Tell me when**, for each area: its text changes, it contains or no longer contains a word, its number falls below or rises above a value, it disappears or comes back, something new is added to it, a word or a picture appears in it, it's a different picture, or it looks a little, clearly or very different. The app offers what fits. Details are in the [design](superpowers/specs/2026-12-27-choose-what-to-watch-design.md).

**Getting the page ready** (since milestone 10): the user closes popups, taps, scrolls and hides parts on a page that stays open for them, and the app writes down each step. Details are in the [design](superpowers/specs/2026-12-27-choose-what-to-watch-design.md).

**Areas that come and go:** for something like an "On hold" banner, the area can be marked "may disappear". AI sets this when it fits, and the user can change it **(proposed)**.

**What matters to you**, in the user's own words, is optional. AI uses it for areas where the text changes or something new appears. Left empty, the user hears about all of that.

### 4.4 Checking a page

**Schedule**

- Every X minutes, hours or days. The default is 1 hour and the minimum is 5 minutes **(proposed)**.
- Optional active hours and days, in the account's time zone.
- **Check now** works at any time.
- After downtime, an overdue watch is checked once, not once for each missed slot **(proposed)**.

**Loading the page**

- **Quick fetch** loads only the page's HTML, without scripts, styles or images **(proposed)**. **Browser** loads the page completely. Both use Chromium, so they can't disagree about how the text reads. The default is **Automatic**: at setup the app tries both and uses quick fetch only if it finds the same area values **(proposed)**.
- A watch with a login always uses the browser. So does one with an area that is compared as a picture.
- If a quick fetch stops finding an area or meets a Cloudflare challenge, the check is repeated in the browser **(proposed)**.

**Getting the page ready.** A watch can have up to 20 steps that are done before its areas are read: tapping, scrolling to the end, and hiding a part. A tap is only done if it's certain that it's the same thing. A step that has to work and doesn't is the problem **Can't tap**, and never a change. A tap that the user was asked about is done at most once in a check.

**Watching an API** (since December 2026). A watch is either a web page or an API that answers with JSON. An API is asked without the browser, by a container of its own, with GET or POST and with fixed headers and address parameters. The user ticks values in the answer, and an entry of a list is found by its id. An error, also one with status 200, and an answer of another shape are problems and never changes. Details are in the [design](superpowers/specs/2026-12-29-api-watches-design.md).

A value that is the address of a picture, a video or a sound is shown as that. The app suggests the type, and the user can change it. Pictures are downloaded at each check, kept as a small copy, and compared as pictures. Video and sound play through the app, and aren't stored. Details are in the [design](superpowers/specs/2026-12-30-api-media-design.md).

**Comparing pictures** (since milestone 11). "It's a different picture" compares the image itself, whatever its address, size or quality. "It looks different" compares what can be seen there. The app takes a new picture only as the starting point when it tells about a change, so small steps add up. A difference is believed when it's still there a few seconds later, and also when the page is loaded once more. If something covers the area, if it keeps moving, or if its picture doesn't load, that's a problem and never a change.

**Deciding what happened.** Steps 1 to 3 are about the whole page, and the first match ends the check. Steps 4 to 6 are done for each area separately, so a missing area never hides a change in another one **(proposed)**.

1. The page didn't load → problem: **Page error**. The app says which: the site doesn't answer, is too slow, refuses, has a problem of its own, the page is gone, or the address isn't a web page **(proposed)**.
2. Cloudflare is blocking it → try FlareSolverr (4.5). Still blocked → problem: **Blocked by Cloudflare**.
3. The login is signed out → follow the login's setting (4.2).
4. An area is missing, or is empty when it had content before → reload once and look again.
   - Still missing → problem: **Area not found**, with a "Find it again" button. If the area is marked "may disappear", it counts as empty instead.
   - There but empty → "empty" is its new value, so this is a change.
5. The text matches the last good version, ignoring differences in spacing → no change.
6. The text differs → it's a change. All changed areas from one check are saved as one change with its screenshots, then the app decides whether to alert (4.6).

Since milestone 9, an area can have a rule of its own (4.3). Then the rule decides in steps 4 to 6: it alerts when its condition becomes true, and again only after it was untrue in between. A number that changed without meeting the rule is kept as an ignored change with the reason. An area that is watched for disappearing counts as gone only if that's certain: if it could be elsewhere on the page, or the page was rebuilt, it's the problem **Area not found**.

**Problems**

- A problem never counts as a change and never replaces the last good version.
- An expired login alerts straight away. Other problems alert after three failed checks in a row, once per problem. Later checks clear the problem automatically when they succeed **(proposed)**.
- Every problem says what happened, when it started and what to do next.

### 4.5 Cloudflare

FlareSolverr runs as its own container. It is off until the user turns it on in `.env`, because it needs a download of 1 GB and up to 600 MB of memory **(proposed)**. It is used only when a check meets a Cloudflare challenge. It must not be reachable from outside the server.

**How it works**

1. The app recognises the challenge page.
2. It asks FlareSolverr to open the address. FlareSolverr returns the page, the cookies and the browser identity it used.
3. The app adds those cookies to its own browser, uses the same browser identity and the same outgoing internet address, and loads the page with the login's session.
4. It keeps the clearance for that site and reuses it until Cloudflare challenges it again. A site that never lets the app in is asked less and less often, at most once a day in the end **(proposed)**.

**This is the biggest technical risk in the project.** FlareSolverr's documentation says its cookies work elsewhere if the browser identity matches. Cloudflare's documentation says clearance is tied to the device it was issued to, to prevent reuse across machines. Some sites will probably refuse step 3. FlareSolverr also accepts only cookies, so it can't carry a session kept in other browser storage.

If step 3 is refused, the app tries these in order **(proposed)**:

1. Let FlareSolverr load the page itself, passing the login's cookies if there are any, and use the page it returns. It is shown in the app's own browser with scripts off, so that areas and pictures work as always. A session that needs more than cookies doesn't work this way.
2. Report **Blocked by Cloudflare** and say why. If the watch has a login, the app offers to open the login browser, where the user can pass the challenge while signing in.

For a page without a login, "blocked" is the end of the road in version 1. The app doesn't offer to pass the challenge by hand, because that clearance may not last and the user could be asked again and again **(proposed)**. When the user passes one anyway while signing in, the app keeps it for its watches.

Results also depend on where the app runs, because sites are often stricter with data-centre addresses than home ones. This hasn't been tested with real sites yet, and the README says so. The app never promises that a site will work.

### 4.6 AI

AI runs through LiteLLM, in a container of its own **(proposed)**. LiteLLM's releases were tampered with twice in 2026 to steal passwords and keys. In there, a bad one would find one model's key and the texts it's given, but no logins, no Telegram token and no database. No package in it is younger than 14 days.

It has three jobs:

| Job | When it runs | What it returns |
|---|---|---|
| **Setup** | Creating a watch, or "Find it again" | Areas to watch, with names |
| **Filtering** | Only when the text changed and "Tell me when" is filled in | Alert or ignore, with a reason |
| **Summary** | Only when an alert will be sent | One plain sentence, and the words to highlight |

Filtering and summary share one request **(proposed)**.

**Rules**

- **When unsure, alert.** A missed change is worse than an unnecessary alert. AI can answer "unsure", and a "no" about a text that had to be shortened doesn't count **(proposed)**.
- **Rules decide first.** If a rule says that a change is worth an alert, AI isn't asked. AI only sees the areas that it decides about.
- **Nothing disappears.** Changes that AI ignored stay in the history with the reason, on a list of their own. The home screen shows how many there were this week **(proposed)**.
- **The app works without AI.** With no model set up, the user picks areas by hand, every change alerts, and alerts show the plain before and after.
- **A slow model holds up nobody else.** Each model has a line of its own: a local one answers one question at a time, a hosted one two **(proposed)**.
- **If AI fails**, the change alerts with the plain before and after. It is never held back: 10 minutes after a change was found, AI isn't asked any more **(proposed)**.
- **No wrong numbers.** If AI's sentence has a number that isn't in the texts, the alert shows the plain before and after instead **(proposed)**.
- **Small steps add up.** AI sees the previous version and the last version the user was alerted about, so a slow drift isn't ignored step by step **(proposed)**.
- **Corrections count.** "Not useful" on an alert and "Should have told me" on an ignored change are kept as examples for that watch's later decisions **(proposed)**.

**Models and privacy**

- The user can add several models: hosted providers, or a local one such as Ollama. One is the default. Each watch uses the default, another model, or no AI.
- Before the first model of a provider is saved, the app explains that page text will be sent there. Ollama's cloud models count as hosted **(proposed)**.
- Passwords, cookies, sessions and addresses are never sent to AI.
- A model's key belongs to its address. For another address, it has to be entered again **(proposed)**.
- Page text is untrusted. A page could contain instructions aimed at the AI, so AI can only return the fixed answers in the table above and can't take actions.
- Answers are checked against a fixed structure. A badly formed answer is retried once, then treated as an AI failure.
- Settings shows how many requests and tokens each model used this month **(proposed)**.

### 4.7 Changes and history

- The home screen lists changes, newest first and grouped by day. Anything that needs the user sits at the top.
- Each change shows the summary, the text before and after with differences highlighted, a screenshot from before and after with the area marked, for an area that is compared as a picture how it looked before and after, what the user asked for, and whether the alert was delivered.
- Changes are unread until opened. "Mark all read" is available.
- A quick-fetch watch has no page to photograph, so the app takes its screenshot in the browser only when it finds a change. The first such change has no "before" picture unless one was taken at setup **(proposed)**.
- Text history is kept until the watch is deleted. Screenshots are deleted after 90 days, which can be changed in Settings **(proposed)**. The picture that an area is compared with stays as long as its watch.

### 4.8 Managing watches

- The Watches tab shows each watch's current value, when it last changed, when it was last checked and any problem.
- Search by name, address or tag. Filter by tag and state. These appear once there are more than 5 watches **(proposed)**.
- Pause, resume, edit, duplicate and delete.
- Select several to pause, resume, tag, check now or delete. What is left out, such as a paused watch for "check now", is said **(proposed)**. A tag can be taken away the same way **(proposed)**.
- Deleting a login shows which watches use it, and pauses them **(proposed)**.

### 4.9 Alerts

There are two channels: **app push** and a **Telegram bot**. Each can be switched on or off for the whole app and overridden per watch.

| Alert | Example | Opens |
|---|---|---|
| Change | "Order 4821: Delivery moved from 14 Jan to 2 Feb" | That change |
| Sign-in needed | "Supplier portal signed you out. 3 watches paused." | The login browser |
| Problem | "Visa appointments: blocked by Cloudflare since 08:15" | That watch |

**App push**

- The user turns it on separately on each device, by tapping a button. Settings lists the devices, each with "Send test" and "Remove".
- Signing out ends a device's alerts, and so does changing the password on another device. Signing in again on the device brings them back.
- A phone that is switched off gets its alerts for up to a day afterwards.
- It needs a secure (https) address. Without one, the app explains why push isn't available and points to Telegram.
- On an iPhone or iPad it works only after the app is added to the Home Screen. The app shows how.

**Telegram**

- The user creates a bot with Telegram's BotFather, pastes its token into the app, and opens the bot with a link from the app. The link carries a code that works for 15 minutes, so a stranger who finds the bot can't be connected. The app shows who opened it and asks the user to confirm. From then on the bot ignores everyone else.
- Alerts about changes have **Open page** and **Pause** buttons. Sign-in alerts have a **Sign in** button that opens the app.
- The app collects messages from Telegram itself, so it works without a public address **(proposed)**.
- Setup says that Telegram can read what the bot sends.

**Delivery:** failed alerts are retried for an hour: after 30 seconds, then 1, 2, 5, 10 and 15 minutes, and then every 15 minutes, or later if the service asks for that. After that the change is marked "not delivered" and the home screen says so **(proposed)**. If no channel is set up, the home screen says that too.

### 4.10 Installable app (PWA)

- A manifest with the full name "Change Detector" and the short name "Detector" **(proposed)**, opening in its own window.
- Icons made from the logo: standard, maskable for Android, Apple touch, and single-colour for the notification badge.
- Screen rotation is never locked, so the app adapts as the phone folds.
- Offline, the app opens and says it's offline. It doesn't keep page content on the device **(proposed)**.

## 5. Interface

The [screen designs](design/screens.html) set the direction. Build with shadcn components and Lucide icons.

**Navigation:** Changes (home), Watches, Logins, Settings.

**Settings** has five sections: General, Alerts, AI, Cloudflare and Account. From 600 px their list is beside the open section, below that it comes first. A red dot marks a section that needs the user.

The side menu has a theme switcher at the bottom, if the window is tall enough. The icon of a menu entry moves when it's clicked.

| Width | Layout |
|---|---|
| 280 to 599 px | One column, tabs at the bottom |
| 600 to 1023 px (unfolded Fold, tablet) | Narrow icon menu, with the list and details side by side |
| 1024 px and up | Full side menu, which can be collapsed, list and details |

**Rules**

- No sideways scrolling at 280 px, apart from inside a page screenshot.
- Folding or unfolding keeps the user's place and anything they've typed.
- Touch targets are at least 44 px.
- Light and dark modes follow the device, and can be set by hand.
- Text contrast meets WCAG AA. Everything works by keyboard, and reduced-motion settings are respected.
- With text twice as large, nothing is lost on a phone, and nothing scrolls sideways. The same goes for a folded phone held sideways **(proposed)**.
- The title of a tab says what's open, such as the name of the watch **(proposed)**.
- Lists update without reloading the page.
- Empty screens say what to do first.

**Look**

| Use | Light | Dark |
|---|---|---|
| Background | `#F4F7F7` | `#0C1C20` |
| Surface | `#FFFFFF` | `#13292E` |
| Text | `#102A30` | `#E6F0F0` |
| Quiet text | `#54696E` | `#9DB3B6` |
| Main button | `#0B4550` | `#FFB71B` |
| Changed words | `#FFD166` | `#FFB71B` |
| Needs you | `#B53A1E` | Lighter shade, to meet contrast |

Yellow works like a highlighter: it marks what changed. The one exception is the main button in dark mode. Red is only for things that need the user, and for confirming a deletion. The typeface is Schibsted Grotesk, served by the app itself.

**Wording:** plain sentences that say what happened and what to do. For example, "Supplier portal signed you out", not "Authentication error 401".

## 6. Security

- Passwords, sessions, model keys, the headers and parameters for APIs and the Telegram token are encrypted in the database. The key is in the server's `.env` file, not in the database.
- A saved password can be replaced or deleted, but never viewed.
- Passwords, cookies and tokens never appear in logs, error messages or API responses. Screenshots are never taken while signing in.
- The browser, FlareSolverr and the fetcher run on networks that can't reach the database. The fetcher also refuses the app's own addresses, for installations where all containers share one network.
- What was entered for one API is never sent to another site, also not through a redirect. It's never sent for pictures, video and sound.
- For playing, the app's API reaches the fetcher over a network that only these two are on. It asks for the address of a saved value, so nobody can have it fetch something else. Pictures are unpacked in the fetcher, each in a process of its own with limits.
- Checks can't open the app's own internal services, including through a redirect. Pages on the user's home network are allowed **(proposed)**.
- Only Caddy is reachable from outside.
- Backups contain encrypted data but not the key. `make backup` reminds the user to store the key separately. Without it, logins, model keys, the keys of APIs and the Telegram token must be entered again.
- A restore that fails changes nothing. Before it starts, what's there is backed up. Afterwards everybody has to sign in again, or a device that was signed out after the backup would be back **(proposed)**.

The user is responsible for respecting the terms of the sites they watch. The setup screen says so once **(proposed)**.

## 7. How it's built

### Approaches considered

| Approach | For | Against |
|---|---|---|
| 1. Everything in one backend container, with SQLite | Fewest parts, simple backup | A browser crash takes the app down |
| **2. Separate checker and browser, with PostgreSQL (chosen)** | Failures stay away from the app. No separate queue to run | Two or three more containers, more memory |
| 3. As 2, plus Redis and Celery with several checkers | Handles thousands of watches | Extra upkeep with no benefit for one person |

The product owner chose **approach 2**.

### Structure

```
                 ┌─ everything else ─→ frontend (Next.js 16)
Browser → Caddy ─┤
                 └─ /api/* ─→ api (FastAPI) ─┬─→ db (PostgreSQL: data and jobs)
                                             └─→ fetcher (video and sound)

checker (same code as api) ─┬─→ db
                            ├─→ api (pictures and touches of the login browser)
                            ├─→ browser (Chromium through Playwright)
                            ├─→ flaresolverr
                            ├─→ ai (LiteLLM) ──→ AI models
                            ├─→ fetcher ───────→ APIs
                            └─→ Telegram, push services
```

| Container | Job |
|---|---|
| `caddy` | One address for everything, with automatic https |
| `frontend` | Next.js 16, shadcn, Lucide |
| `api` | FastAPI: accounts, data, live updates. Passes the login browser's pictures and touches on |
| `checker` | Schedule, checks, alerts, login browser. Decides what AI is asked |
| `ai` | Asks AI models, for the checker only |
| `fetcher` | Asks APIs, and gets the pictures, videos and sounds in their answers |
| `browser` | Chromium for checks and the login browser |
| `flaresolverr` | Cloudflare challenges, if it's turned on |
| `db` | PostgreSQL, with Alembic migrations |

### Requirements

- **Home or rented server.** Both use the same containers and commands. Only the address setting differs:

  | Where | Address | App push | Telegram |
  |---|---|---|---|
  | Rented server, or home with a public domain | https, set up by Caddy | Yes | Yes |
  | Home network only | Plain http | No, unless the user sets up a trusted certificate | Yes |

- **One domain.** Caddy sends `/api/*`, including live connections, to FastAPI and everything else to Next.js. The address is a setting. Caddy can also serve plain http, for home networks or behind another proxy **(proposed)**.
- **Jobs in PostgreSQL.** A job whose checker stops is picked up again. Two checkers must never run the same job, so that more can be added later.
- **Browser limits.** Two pages at a time by default, with a memory limit and a time limit per check. A check that waits for FlareSolverr lets another one go first **(proposed)**. A crashed browser restarts by itself.
- **Matching versions.** Playwright needs the same major and minor version in the browser container and the Python code. Pin both together. FlareSolverr's version is pinned as well, and a test makes sure that the app claims the same as its browser says **(proposed)**.
- **Only the checker talks to the browser.** The API isn't on the browser's network, where the pages being watched could reach it. The checker connects to the API, never the other way round.
- **Login browser.** It shows a live picture of the page and passes input back. It is not a remote desktop (VNC) view, which would be unusable at 280 px.

### Commands

| Command | Does |
|---|---|
| `make setup` | Creates `.env` with generated secrets |
| `make up` / `make down` / `make logs` | Runs, stops and follows the app |
| `make dev` | Runs with live reload |
| `make test` / `make lint` | Runs all tests and code checks |
| `make migrate` / `make migration name=…` | Applies or creates database migrations |
| `make backup` / `make restore file=…` | Saves or restores data and screenshots |
| `make reset-password` | Sets a new account password |
| `make try-ai` | Asks the default AI model examples with known answers **(proposed)** |

A new server needs only Docker, `make`, a copy of the repo, `make setup` and `make up`.

## 8. How we'll know it works

The repo includes a small **test site (proposed)** with a sign-in page, sessions that expire on demand, renewing cookies, noisy page parts and a fake challenge page. Automated tests use it to prove:

1. A page behind a login is checked repeatedly after one sign-in, for each kind of browser storage in 4.2.
2. A renewed cookie is saved and used by the next check.
3. An expired session creates one sign-in alert, no change, and paused watches that resume after signing in.
4. **Sign in for me** recovers from an expiry, and a wrong password is tried only once.
5. A challenge page, a server error and a missing area each create a problem, not a change. An area that empties, or one marked "may disappear" that goes away, creates a change. A missing area doesn't hide a change in another area.
6. With AI failing or switched off, every real change still alerts.
7. An ignored change appears in the history with a reason.
8. No password, cookie or token appears in logs, API responses or AI requests.
9. Killing the browser or checker during a check leaves the app usable, and the check is retried.
10. Every screen works at 280, 344, 390, 720 and 1280 px without sideways scrolling.
11. Each rule alerts when its condition becomes true and stays quiet at a near miss. Watches from before there were rules go on unchanged.
12. A popup that comes late, only sometimes, in a frame or in a web component is closed and never causes a change. If something else is in the place of a button, it isn't tapped.
13. The same image with another address, size and quality is no change, and another image is. An advert that is another one at each visit, a slide show, a popup in front of an area and a picture that doesn't load are problems and never changes.

Checked by hand before release, see [the checklist](checklist.md):

- Signing in to a real site through the login browser on a phone.
- Push on Android, iPhone and desktop, and Telegram.
- A list of real Cloudflare-protected sites, with the results written down.
- Setting up a watch with AI in under a minute.

## 9. Order of work

| Milestone | Result |
|---|---|
| **1. Prove the risky parts** | A throwaway test of saving and reusing sessions, the login browser on a phone, and passing FlareSolverr's clearance to our browser. Findings may change 4.2 and 4.5 |
| **2. Foundation** | Containers, account, database, app layout, installable app |
| **3. Watching** | Watches, picking areas by hand, schedule, checks, history |
| **4. Alerts** | Push and Telegram |
| **5. Logins** | Login browser, saved sessions, expiry, **Sign in for me** |
| **6. Cloudflare** | FlareSolverr with its fallbacks |
| **7. AI** | Setup, filtering, summaries, corrections |
| **8. Finish** | Bulk actions, backup and restore, narrow-screen and accessibility pass |
| **9. Choose** | A screen for choosing what to watch, with rules for each area |
| **10. Get it ready** | Closing popups, tapping, scrolling and hiding parts before every check |
| **11. Pictures** | Comparing pictures, and boxes drawn on the page |

Milestones 9 to 11 came after version 1 and follow [their own design](superpowers/specs/2026-12-27-choose-what-to-watch-design.md).

### What milestone 1 must show **(proposed)**

**Outcome:** the tests on our own test site passed. The product owner chose to skip the real phone and real sites, also at the start of milestones 5 and 6. So the rows about sessions, the login browser and Cloudflare are all still open. Milestone 7 was built without a real AI model, for the same reason. See the findings of [milestone 1](findings/milestone-1.md), [milestone 5](findings/milestone-5.md), [milestone 6](findings/milestone-6.md), [milestone 7](findings/milestone-7.md) and [milestone 8](findings/milestone-8.md).

Before those checks, the product owner names two or three real sites, ideally one with a login and one behind Cloudflare. **These haven't been chosen yet.** Tests run from a home address and from a rented server where possible.

| Test | Good enough to continue | If not |
|---|---|---|
| Saved sessions | Works on the test site for every kind of storage in 4.2, and on the named login site | Stop and rethink with the product owner. This is the reason the app exists |
| Login browser | Signing in works on a phone at 280 px | Try another way of showing the page before milestone 5 |
| Cloudflare | Our browser accepts the clearance, or FlareSolverr can load the page itself | The product owner decides whether to keep FlareSolverr or only report blocks |

## 10. Left to the builder

- Database tables, API endpoints and code layout.
- Python and JavaScript libraries beyond those named here.
- How live updates and the login browser's picture are sent.
- How areas are located again after small page changes, within the rules in 4.4.
- Whether and how to watch what's inside embedded frames (iframes) and web components (shadow DOM). Version 1 can't so far.
- Exact AI prompts, and how long pages are shortened to fit a model.
- Pinned versions of everything.
