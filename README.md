# Change Detector

Watches web pages for you, including pages behind a login, and tells you when something you care about changes. It's installed on your own computer or server, for one person.

It shows every change with the text and a picture from before and after, and alerts you on your phone or in Telegram. AI can find what matters to you, leave out the rest, and sum up what changed.

> **Version 1 is complete, but nobody has used it for real yet.** Everything is tested automatically against pretend sites and services. Real logins, phones, AI models and sites behind Cloudflare are still to be tried. [This list](docs/checklist.md) says how, and what matters most.

## Install

You need Docker with Compose, `make`, and about 1 GB of free memory. With 20 watches it uses about 500 MB, and more for a moment while it opens heavy pages. AI needs 250 MB more, but only once you've added a model.

```bash
git clone https://github.com/mmhy2003/MegooChangeDetector.git
cd MegooChangeDetector
make setup
make up
```

`make up` prints the address and a setup code. Open the address, enter the code and choose a password.

## Watch a page

1. Choose **Add a watch**, enter the address and load the page.
2. A screen with the page opens. Tap on what you care about: a text, a number, a picture, a list or an empty place. **Larger** and **Smaller** adjust it, and **Find on the page** helps on a small screen.
3. Say when you want to hear about it, such as "it falls below 45", "it disappears or comes back" or "something new is added", and choose **Add**. You can add up to 20 parts.
4. **Done** brings you back. Choose **Start watching**. It checks every hour, unless you choose otherwise under **More options**.

You hear about a limit once, when it's crossed: "below 45" tells you again only after the number was 45 or more in between.

### Watch how something looks

- **A picture:** tap on it. "It's a different picture" tells you when the site shows another image there. The same image with a new address, size or quality doesn't count, and neither does a label on top of it. "It looks different" compares everything that can be seen there.
- **Anything else:** choose **Draw a box** and drag its corners. You can also use the arrow keys, or type its place.
- Say how much has to change: **A little** is from 0.5% of the surface, **Clearly** from 5%, **Very** from 25%. For a price, tap on the number instead: a new digit is too small to be noticed in a picture.

If a popup covers the part, if it keeps moving, or if its picture doesn't load, you get a problem and never a false change. Hide adverts and slide shows under **Get it ready**. A box stays at its place on the page, so it shows something else when the text above it grows.

Changes appear on the home screen by themselves. To pause, tag, check or delete many watches at once, choose **Select** above the list.

### If something is in the way

If a popup covers the page, the screen starts with **Get it ready**. Use the page as you normally would: close popups, tap "Show more", scroll to the end, or hide an advert. After each tap you see the page anew, which takes 1 to 3 seconds. The app writes down each step and does the same before every check.

- **"If it's there"** is for popups, which don't always show up. **"Has to be there"** is for the rest: if the app can't find it, you get a problem and never a false change.
- **Every step really happens, at every check.** The app asks you before a tap like "Order now" or "Delete", but it can't recognise every one.
- If the app isn't sure that it has found the same button, it doesn't tap.
- Typing and choosing from lists aren't possible yet.

## Watch an API

Many sites and services give their data as JSON. The app can ask such an API directly, without the browser, and watch single values in the answer.

1. Choose **Add a watch**, then **API**, enter the address and choose **Fetch**. If the API needs a key, open **Request options** first and add it as a header, such as `Authorization` with `Bearer my-key`, or as an address parameter.
2. Tick what you care about: a value, a list or everything. Lists open with a tap.
3. For a value in a list, say how its entry is found: "The one with id 4821, wherever it is", or always the first one. Then say when you want to hear about it.

- **Your key is stored encrypted and never shown again.** It's only sent to the site you entered it for, also when that site redirects to another one.
- **An error is never a change.** If the API doesn't answer, refuses, or sends something else than JSON, you get a problem. Only an API that reports errors in a way of its own, such as `"status": "error"` with everything else in place, can't be told from a change.
- **With POST, the app sends the same text at every check.** Use it only for requests that ask for something.
- **Pictures, video and sound:** if a value is the address of one, the app suggests to show it as that. A picture is kept and compared, so you only hear about it when it's really a different one. Video and sound play through your server, and nothing of them is stored.
- **Such addresses often expire.** Then a video plays again after the next check. Your key isn't sent for media, so pictures that need it can't be shown.
- The app reads up to 2 MB, and only the page of the answer that the address gives. Tokens that expire can't be renewed yet.

## Watch pages behind a login

1. Under **Logins**, add a login with the site's sign-in address. The site opens in a browser that runs on your server.
2. Sign in as usual, go to a page that only you can see, and choose **Save session**.
3. Choose this login when you add a watch.

Your session is stored encrypted, and renewed with every check. When the site ends it, the watches wait and you get one alert, with a link to sign in again. With **Sign in for me**, the app tries that once by itself. It can't enter codes, and passkeys don't work.

## Watch sites behind Cloudflare

Some sites let nobody in until a check by Cloudflare has passed. The app can ask [FlareSolverr](https://github.com/FlareSolverr/FlareSolverr) for help. It's off by default, because it downloads 1 GB and needs up to 600 MB more memory while it's working.

To turn it on, set `COMPOSE_PROFILES=cloudflare` in `.env` and run `make up`. Empty it to turn it off again. **Settings**, **Cloudflare** shows whether it's running.

> **Not tried with real sites yet.** It works on our own test site, which only pretends to be Cloudflare.

- It won't work everywhere. Where it doesn't, the watch says **Blocked by Cloudflare**, and the app asks that site less and less often.
- A server in a data centre is refused more often than a computer at home.
- It works together with logins that only need cookies. Sometimes you can pass the check yourself while you sign in; the app then keeps that for its watches.
- The app doesn't solve captchas, use other people's addresses, or hide that it's a program.

## Say what matters, in your own words

With an AI model, you write "the price falls below 500", and the app finds the right part of the page. A change that isn't what you asked for doesn't alert you, and each alert says in one sentence what changed. Without a model, everything else works as before.

Add a model under **Settings**, **AI**. The app tries it at once and says whether it works.

| | Hosted: OpenAI, Anthropic, Google, Mistral, OpenRouter | On a computer of yours: Ollama |
|---|---|---|
| What you need | A key from the provider. You pay for what you use | A model that fits into your memory, such as `qwen3.5:4b`. A graphics card helps a lot |
| Where your pages go | Their text is sent to the provider, also of pages behind a login. Passwords and sessions never are | Nowhere. But models whose name ends in `cloud` run at Ollama's |
| Time for one change | Seconds | On a server from 2013 without a graphics card, 14 to 28 seconds with small models |

> **Not tried with real hosted models yet,** and hardly with local ones. `make try-ai` asks your default model 26 examples with known answers, and says what it got wrong. With a hosted model, that costs a few cents.

- **When AI isn't sure, or doesn't answer, you're alerted.** That can take up to 13 minutes, usually much less.
- What it ignored stays on a list of its own, with the reason. The home screen says how many there were.
- **Not useful** on an alert, and **Should have told me** on an ignored change, teach it for that watch.

**Ollama on the same computer:** use the address `http://host.docker.internal:11434`. It has to listen on the network, with `OLLAMA_HOST=0.0.0.0`. Ollama has no password, so make sure that others can't reach port 11434.

## Get alerts

Both are under **Settings**, **Alerts**, and each watch can differ under its **More options**.

- **App alerts:** choose **Turn on for this device** on each phone or computer. This needs an `https://` address. On an iPhone, first add the app to the Home Screen; the same place shows how.
- **Telegram:** make a bot with @BotFather and paste its token. This works on any address, also at home.

If the app was installed under its old name, "Megoo", a phone may take a while to show the new one. On an iPhone, remove it from the Home Screen, add it again, and turn app alerts on again.

An alert that can't be delivered is tried again for an hour. After that, the change says "Not delivered". You're also alerted when a watch fails three times in a row.

## Where it runs

The settings are in `.env`. Run `make up` again after changing them.

| | At home | On a server with a domain |
|---|---|---|
| `SITE_ADDRESS` | `:80` | `changes.example.com` |
| Address | `http://` and your computer's network address | `https://changes.example.com` |
| Before you start | Nothing | Point the domain at the server, and open ports 80 and 443 |

- **Port 80 is taken:** set `HTTP_PORT`, for example to `8088`.
- **There's already another proxy:** keep `SITE_ADDRESS=:80`, set `HTTP_PORT`, send the proxy there, and set `TRUSTED_PROXIES`. If that proxy runs on the same computer, `make proxy-address` shows the value.

## Look after it

| | |
|---|---|
| Update | `git pull`, `make setup`, `make up` |
| Forgotten password | `make reset-password` |
| Stop, keeping your data | `make down` |
| See what it's doing | `make logs` |
| Save everything, or bring it back | `make backup`, `make restore file=…` |

## Back up

`make backup` saves everything to one file in `backups/`, while the app goes on: watches, history, pictures, logins and settings. `make restore file=backups/megoo-….tar` brings it back.

- **Keep a copy of `ENCRYPTION_KEY` from `.env` somewhere else.** It isn't in the backup. Without it, you'd have to sign in to your logins again, and enter the keys of AI models and APIs and the Telegram token again.
- **Copy the file to another computer.** It holds the texts and pictures of your pages, also of private ones, so only you should be able to read it.
- **Restoring replaces everything.** It first backs up what's there, and until the last moment nothing is changed. Afterwards, every device has to sign in again, with the password from the time of the backup.
- Old backups stay until you delete them. This removes those that are older than 30 days: `find backups -name "*.tar" -mtime +30 -delete`

To do it every night, add a line like this with `crontab -e`:

```
15 3 * * * cd /home/you/MegooChangeDetector && make backup > /dev/null
```

**To move to another server:** install the app there as above, up to `make setup`. Copy `ENCRYPTION_KEY` from the old `.env` into the new one, copy the backup, and run `make restore file=…` and then `make up`. Stop the old one with `make down`, or both check your pages. If the address has changed, enter the new one under **Settings**, **Alerts**, and turn app alerts on again on each device.

## Work on it

`make dev` starts it with live reload on <http://localhost:8080>, with its own database. `make test` runs every test, and `make lint` every code check. `make` lists all commands.

| Folder | What's in it |
|---|---|
| `backend/` | FastAPI and the database |
| `frontend/` | Next.js |
| `e2e/` | Tests of the whole app in a real browser |
| `ai/` | Asks AI models through LiteLLM, kept away from everything else |
| `fetcher/` | Asks APIs, kept away from everything else |
| `browser/` | The browser that opens the pages, kept away from everything else |
| `testsite/` | A pretend website with sign-ins, for tests |
| `docs/` | Requirements, designs, plans and findings |
