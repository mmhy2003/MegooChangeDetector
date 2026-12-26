# MegooChangeDetector

Watches web pages for you, including pages behind a login, and tells you when something you care about changes. It's installed on your own computer or server, for one person.

> **Being built.** You can install it and create your account, but it can't watch pages yet. See the [plan](docs/PRD.md).

## Install

You need Docker with Compose, and `make`.

```bash
git clone https://github.com/mmhy2003/MegooChangeDetector.git
cd MegooChangeDetector
make setup
make up
```

`make up` prints the address and a setup code. Open the address, enter the code and choose a password.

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

Keep a copy of `SECRET_KEY` from `.env` somewhere safe.

## Work on it

`make dev` starts it with live reload on <http://localhost:8080>, with its own database. `make test` runs every test, and `make lint` every code check. `make` lists all commands.

| Folder | What's in it |
|---|---|
| `backend/` | FastAPI and the database |
| `frontend/` | Next.js |
| `e2e/` | Tests of the whole app in a real browser |
| `testsite/` | A pretend website with sign-ins, for tests |
| `spikes/` | Throwaway experiments |
| `docs/` | Requirements, designs, plans and findings |
