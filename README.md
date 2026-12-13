# Porchlight

A web app for one household's money: what was spent and on what, which bills are coming, what is in every account, and net worth over time. You run it yourself, and the data stays in one SQLite file.

**[porchlight.fyi](https://porchlight.fyi)** shows it off, with a demo you can click around in.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/home-dark.webp"><img src="docs/home-light.webp" alt="The home screen: spending this month against usual, purchases to review, categories and coming bills"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/phone-dark.webp"><img src="docs/phone-light.webp" alt="Home, review, spending and recurring bills on a phone"></picture>

- **Spending**: card and bank transactions with categories you can correct, rules, card payments and transfers left out so nothing counts twice, refunds matched to their purchase
- **Bills**: recurring charges found in your transactions, with the next date and amount
- **Accounts**: balances and history for banks, cards and brokerages, with holdings, dividends and activity
- **Net worth**: accounts plus a house, a car or anything else you enter, less what is owed on them
- **Planning**: monthly burn and runway, a simple projection, the yield on idle cash

Banks and cards come from [SimpleFIN](https://www.simplefin.org), brokerages from [SnapTrade](https://snaptrade.com). Both are separate services with their own accounts and terms, both are optional, and the app only ever reads through them. US dollars and US institutions are what it is built for.

## Try it with made-up data

You need Docker with Compose 2.24 or later. Clone this repository, and in its folder:

```
docker compose build
docker compose run --rm -e FINANCE_DB_PATH=/data/demo.db porchlight python -m backend.scripts.seed_demo
FINANCE_DB_PATH=/data/demo.db docker compose up -d
```

Open http://localhost:8000. The demo is a household of eight accounts with two years of history, in a file of its own.

## Run it with your data

```
cp .env.example .env
docker compose up -d
```

Fill in `.env` as below, and run `docker compose up -d` again after each change. It holds keys that can read your accounts: keep it out of git (it is ignored) and out of backups you share.

**Banks and cards.** Sign up at the [SimpleFIN Bridge](https://bridge.simplefin.org), connect your banks there, and create a setup token. Then:

```
docker compose run --rm porchlight python -m backend.scripts.connect simplefin <setup token>
```

Put the line it prints in `.env`. A setup token works once.

**Brokerages.** Get a client id and consumer key from the [SnapTrade dashboard](https://dashboard.snaptrade.com), put them in `.env`, then:

```
docker compose run --rm porchlight python -m backend.scripts.connect snaptrade
```

Put the two lines it prints in `.env`, and open the link it prints to sign in to your brokerage. With those lines in `.env`, the same command prints a new link, for the next brokerage or to mend a connection.

Then `docker compose up -d`, and press Sync now in the app. The first sync reads as far back as the bank allows, often 90 days. After that everything syncs every night at 06:00 UTC.

**Things to teach it.** Common national merchants are sorted from the start; when you correct one, choose Always to file the others from that merchant the same way. Deposits it can't place (an unusual payroll text, a transfer from your own checking into a brokerage) are shown as unclassified and left out of net until you say what they are.

## Before you open it up

Porchlight is for one household: everyone who can open it sees and can change everything. Docker Compose starts it **without sign-in and reachable from this computer only**. Before you set `PORCHLIGHT_BIND` to anything but `127.0.0.1`, do one of these:

- keep it on a private network such as a VPN, where you trust every device, or
- turn on sign-in with your own OpenID Connect provider (Authelia, Authentik, Keycloak, Google and others), behind a reverse proxy with HTTPS:

```
AUTH_ENABLED=true
SESSION_SECRET=<openssl rand -hex 32>
OIDC_ISSUER=https://auth.example.com
OIDC_CLIENT_ID=...
OIDC_CLIENT_SECRET=...
OIDC_REDIRECT_URI=https://money.example.com/auth/callback
ALLOWED_USERS=you@example.com
```

On a private network without sign-in, Porchlight answers to addresses and short names. If you reach it by a full host name, put that name in `ALLOWED_HOSTS`; others are refused, so that a web page can't pose as your server.

`ALLOWED_USERS` decides who gets in. Left empty, nobody does. Outside Docker Compose sign-in is on unless you set `AUTH_ENABLED=false`.

The database is not encrypted. Back up the volume like any other private file.

## Settings

All are environment variables. `.env.example` lists the common ones.

| Name | Default | |
|---|---|---|
| `PORCHLIGHT_BIND`, `PORCHLIGHT_PORT` | `127.0.0.1`, `8000` | Where Docker Compose listens |
| `SIMPLEFIN_ACCESS_URL` | | Banks and cards |
| `SNAPTRADE_CLIENT_ID`, `SNAPTRADE_CONSUMER_KEY` | | Brokerages: your key |
| `SNAPTRADE_USER_ID`, `SNAPTRADE_USER_SECRET` | | Brokerages: the user made by `connect snaptrade` |
| `AUTH_ENABLED` | `true` (`false` in Compose) | Sign-in |
| `SESSION_SECRET` | | Signs the session cookie; needed when sign-in is on |
| `SESSION_COOKIE_SECURE` | `true` | Set `false` only to sign in over plain HTTP |
| `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_REDIRECT_URI` | | Your provider |
| `OIDC_SCOPES` | `openid profile email` | |
| `OIDC_CA_BUNDLE` | | Certificates to trust, for a provider behind a private CA |
| `ALLOWED_USERS` | | Names, emails or subject ids, comma separated; `*` is everyone the provider lets in |
| `ALLOWED_HOSTS` | | Host names to answer to while sign-in is off, comma separated. Addresses, `localhost`, names without a dot and `.local`, `.internal` and `.home.arpa` names always work |
| `API_KEY` | | Lets scripts in with an `X-API-Key` header when sign-in is on |
| `APP_ORIGIN` | from `OIDC_REDIRECT_URI` | The public address, if a proxy hides it |
| `CORS_ORIGINS` | none | Other origins that may read the API from a browser |
| `FINANCE_DB_PATH` | `/data/finance.db` | The database |
| `FINANCE_ENABLE_CRON` | `true` | Nightly sync |
| `FINANCE_MERCHANT_HINTS` | `merchant_hints.json` beside the database | Your own merchant names; the shape is `MerchantHints` in `ui/packages/data/src/names.ts` |

Days are counted in US Eastern time. Share prices come from Yahoo Finance. If you give a house its Zillow address, its value is read from that page once a week; that can stop working whenever the page changes, and you can always type the value instead.

## Development

Python 3.12 and Node 22 or later.

```
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt
export FINANCE_DB_PATH=./demo.db FINANCE_ENABLE_CRON=false AUTH_ENABLED=false
python -m backend.scripts.seed_demo
uvicorn backend.app.main:app --reload --port 8000
```

```
cd ui
npm ci
npm run dev      # http://localhost:5174, passes /api on to port 8000
```

`npm run demo` runs the UI alone on made-up data, without the backend. The API is described at `/docs` while the server runs.

```
python -m pytest backend/tests -q
cd ui && npm run check && npm test
```

The backend is FastAPI, SQLModel and SQLite in `backend/app`; what counts as income, spending or a transfer is decided in `backend/app/engine/cashclass.py`. The UI is Svelte, described in [ui/ARCHITECTURE.md](ui/ARCHITECTURE.md).

## Not financial advice

Figures are estimates from what banks, brokerages and Yahoo report. Check your statements before you act on them.
