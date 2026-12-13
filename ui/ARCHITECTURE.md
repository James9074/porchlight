# Porchlight, the interface

Svelte 5 and Vite. One page, hash routes, no server-side rendering. The backend serves the build at `/` and its API under `/api`.

| Folder | What it is |
|---|---|
| `packages/data` | `@fm/data`: the API's answers in one in-memory model, every figure on screen, and the changes a person can make. No DOM. |
| `packages/kit` | `@fm/kit`: router, hotkeys, toasts, virtual lists, theme, charts' arithmetic. Knows nothing about money. |
| `apps/porchlight` | The app: `shell/` (sidebar, bars, palette), `home/`, `places/` (one folder per place), `ui/` and `chart/` (parts), `lib/`. |
| `fixtures` | A made-up household (`make.ts`) and an API that answers from it (`api.ts`). Used by the demo and by every test. |
| `tools` | Screenshots with checks (`shots.py`) and a crawler that opens everything (`every.py`). |

## Commands

```
npm ci
npm run demo         # the made-up household, no server needed
npm run dev          # against a local backend; PORCHLIGHT_API sets where (http://127.0.0.1:8000)
npm run check        # types
npm test             # unit tests
npm run build        # to dist/, what the backend serves
npm run build:demo   # to dist-demo/, the demo as static files
```

With Playwright and Chromium, after `npm run build:demo`:

```
python tools/shots.py --out /tmp/shots      # every place, on phones, folds, laptop, ultrawide, light and dark
python tools/every.py                       # opens every place, detail and link
python apps/porchlight/test/run.py          # boot, refresh, saves, offline, midnight, market hours
```

The demo takes options in the address: `?today=2031-03-02`, `?hour=22`, `?busy`, `?empty`, `?offline`; `apps/porchlight/src/dev/fixture.ts` lists them.

## Data

- `FinanceServer` (`server.ts`) is the whole model without a network. `LiveServer` (`live.ts`) fills it from `/api` and sends each change.
- Starting up only reads. First paint needs a few core answers; the rest is drawn as a skeleton until it arrives, or as "Could not load" when it never does.
- One figure has one definition: the `canon*.ts` files. A screen asks them, it does not add up by itself.
- A holding counts once, at one price. Bills, subscriptions and card payments that describe the same money count once (`ahead.ts`).
- "Today" is the New York calendar day. It rolls over at midnight and on focus, and every range follows it. There are no literal dates.
- Prices are read again every minute while the market is open and the page is visible; everything else on focus, after a sync and after midnight.
- Refreshing never asks a bank. Only "Sync now" does, and it asks twice within an hour of the last time.

## Changes

A change is applied at once, sent through one queue, and has an Undo that sends its real inverse. If it fails it is rolled back, and says so with a Retry. Anything may be sent again when its answer is lost and is never carried out twice: `Idempotency-Key` on `POST` and `DELETE`, and `X-Created-At` on changes to rules and assets, so a reused id is never mistaken for the old row. What-if values never enter a request.

The rule engine in `categorize.ts` mirrors the backend's. `fixtures/patterns.json` holds cases that both sides test.

## Screen

- Layouts follow the window, not the device: phone, two panes, desk, wide. `lib/layout.svelte.ts` decides.
- Back goes where you were. Sheets and menus have their own history entry.
- A crash in a place or a detail is kept to that pane.
- A refresh rebuilds no DOM, scrolls nothing, and keeps focus, forms, selections and searches.
- Privacy mode (`m`) masks every figure.

## Names and private data

The merchant tables hold statement phrases, national brands and large cities. What belongs to one household goes in `merchant_hints.json` beside the database, served by `GET /api/merchant-hints`. Without it, names are a little plainer.

Keep real statements, balances and names out of the repository, tests and comments included.
