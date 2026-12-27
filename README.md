# MegooChangeDetector

Watches web pages for you, including pages behind a login, and tells you when something you care about changes. It's installed on your own computer or server, for one person.

> **Being built.** It watches public pages, shows every change with the text and a picture from before and after, and alerts you on your phone or in Telegram. It can also watch pages behind a login. For sites behind Cloudflare it can ask FlareSolverr for help, which hasn't been tried on real sites yet. Filtering with AI comes next. See the [plan](docs/PRD.md).

## Install

You need Docker with Compose, `make`, and about 1 GB of free memory. With 20 watches it uses about 500 MB, and more for a moment while it opens heavy pages.

```bash
git clone https://github.com/mmhy2003/MegooChangeDetector.git
cd MegooChangeDetector
make setup
make up
```

`make up` prints the address and a setup code. Open the address, enter the code and choose a password.

## Watch a page

1. Choose **Add a watch**, enter the address and load the page.
2. Tap on what you care about, such as a price or a date. **Larger** and **Smaller** adjust it, and **Find text** helps on a small screen.
3. Choose **Start watching**. It checks every hour, unless you choose otherwise under **More options**.

Changes appear on the home screen by themselves.

## Watch pages behind a login

1. Under **Logins**, add a login with the site's sign-in address. The site opens in a browser that runs on your server.
2. Sign in as usual, go to a page that only you can see, and choose **Save session**.
3. Choose this login when you add a watch.

Your session is stored encrypted, and renewed with every check. When the site ends it, the watches wait and you get one alert, with a link to sign in again. With **Sign in for me**, the app tries that once by itself. It can't enter codes, and passkeys don't work.

## Watch sites behind Cloudflare

Some sites let nobody in until a check by Cloudflare has passed. The app can ask [FlareSolverr](https://github.com/FlareSolverr/FlareSolverr) for help. It's off by default, because it downloads 1 GB and needs up to 600 MB more memory while it's working.

To turn it on, set `COMPOSE_PROFILES=cloudflare` in `.env` and run `make up`. Empty it to turn it off again. **Settings** shows whether it's running.

> **Not tried with real sites yet.** It works on our own test site, which only pretends to be Cloudflare.

- It won't work everywhere. Where it doesn't, the watch says **Blocked by Cloudflare**, and the app asks that site less and less often.
- A server in a data centre is refused more often than a computer at home.
- It works together with logins that only need cookies. Sometimes you can pass the check yourself while you sign in; the app then keeps that for its watches.
- The app doesn't solve captchas, use other people's addresses, or hide that it's a program.

## Get alerts

Both are under **Settings**, and each watch can differ under its **More options**.

- **App alerts:** choose **Turn on for this device** on each phone or computer. This needs an `https://` address. On an iPhone, first add the app to the Home Screen; Settings shows how.
- **Telegram:** make a bot with @BotFather and paste its token. This works on any address, also at home.

An alert that can't be delivered is tried again for an hour. After that, the change says "Not delivered". You're also alerted when a watch fails three times in a row.

## Where it runs

The settings are in `.env`. Run `make up` again after changing them.

| | At home | On a server with a domain |
|---|---|---|
| `SITE_ADDRESS` | `:80` | `megoo.example.com` |
| Address | `http://` and your computer's network address | `https://megoo.example.com` |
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

Keep a copy of `ENCRYPTION_KEY` from `.env` somewhere safe.

## Work on it

`make dev` starts it with live reload on <http://localhost:8080>, with its own database. `make test` runs every test, and `make lint` every code check. `make` lists all commands.

| Folder | What's in it |
|---|---|
| `backend/` | FastAPI and the database |
| `frontend/` | Next.js |
| `e2e/` | Tests of the whole app in a real browser |
| `browser/` | The browser that opens the pages, kept away from everything else |
| `testsite/` | A pretend website with sign-ins, for tests |
| `docs/` | Requirements, designs, plans and findings |
