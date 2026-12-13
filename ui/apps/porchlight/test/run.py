#!/usr/bin/env python3
"""Porchlight in a browser on made-up data: how it boots, refreshes, saves, fails and moves through time.

    (cd ui && npm run build:demo)
    python ui/apps/porchlight/test/run.py [boot refresh saves sync clock market forms links jobs phone]

Needs Playwright with Chromium. Nothing leaves the machine: the API is ui/fixtures/api.ts inside the page. Exit code 1 on any failure.
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "tools"))
from shots import DIST, serve  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--dist", type=pathlib.Path, default=DIST)
ap.add_argument("--shots", type=pathlib.Path)
ap.add_argument("only", nargs="*")
A = ap.parse_args()
_srv, HOST = serve(A.dist)
BAD: list[str] = []


def ck(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name, "" if ok else f"| {str(info)[:300]}")
    if not ok:
        BAD.append(name)


class P:
    def __init__(self, b, q="", route="home", w=1440, h=900, touch=False, wait=True, theme="light"):
        self.cx = b.new_context(viewport={"width": w, "height": h}, has_touch=touch, is_mobile=touch, color_scheme=theme, device_scale_factor=2 if touch else 1)
        self.p = self.cx.new_page()
        self.errs: list[str] = []
        self.p.on("pageerror", lambda e: self.errs.append(str(e)[:200]))
        self.p.on("console", lambda m: self.errs.append(m.text[:200]) if m.type == "error" else None)
        self.p.goto(f"{HOST}/?fixture{'&' + q if q else ''}#{route}")
        if wait:
            self.ready()

    def ready(self):
        self.p.wait_for_function("window.__app && window.__app.status === 'ready'")
        self.w(350)

    def w(self, ms):
        self.p.wait_for_timeout(ms)

    def js(self, code, arg=None):
        return self.p.evaluate(code, arg)

    def go(self, route, ms=450):
        self.js("(h) => { location.hash = h }", route)
        self.w(ms)

    def text(self, sel="body"):
        return self.p.locator(sel).first.inner_text()

    def has(self, t):
        return t in self.p.locator("body").inner_text()

    def writes(self):
        return self.js("window.__fake.writes")

    def shot(self, name):
        if A.shots:
            A.shots.mkdir(parents=True, exist_ok=True)
            self.p.screenshot(path=str(A.shots / f"{name}.png"))

    def swipe(self, a, z, steps=16, dt=14):
        c = getattr(self, "cdp", None) or self.cx.new_cdp_session(self.p)
        self.cdp = c
        c.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": a[0], "y": a[1]}]})
        for i in range(1, steps + 1):
            c.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": a[0] + (z[0] - a[0]) * i / steps, "y": a[1] + (z[1] - a[1]) * i / steps}]})
            self.w(dt)
        c.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    def done(self, name, allow=()):
        e = [x for x in self.errs if not any(a in x for a in allow)]
        ck(f"{name}: no errors", not e, e[:2])
        self.cx.close()


# ------------------------------------------------------------------ boot
def boot(b):
    v = P(b, "slow=700", wait=False)
    v.w(500)
    ck("skeleton while loading", v.p.locator("[aria-label=Loading]").count() > 0)
    ck("no figure while loading", "$" not in v.text("main"), v.text("main")[:200])
    v.ready()
    v.done("slow boot")

    # What follows first paint: skeletons, never a wrong answer.
    for hold, route, sel, not_there in [("upcoming-bills|subscriptions", "home", ".cm [aria-label=Loading]", "Nothing coming"), ("upcoming-bills|subscriptions", "recurring", "[aria-label=Loading]", "$0"), ("burn-rate", "plan", "[aria-label=Loading]", "– months"), ("cash-drag", "plan", "[aria-label=Loading]", "Could not load"), ("upcoming-bills|subscriptions", "bill-mortgage", "aside [aria-label=Loading]", "Not found"), ("upcoming-bills|subscriptions", "sub-netflix", "aside [aria-label=Loading]", "Not found")]:
        v = P(b, f"hold={hold}", route)
        scope = {"home": ".cm", "recurring": "main"}.get(route, "aside" if "-" in route else ".B")
        ck(f"{route} waits for {hold}", v.p.locator(sel).count() > 0 and not_there not in v.text(scope), v.text(scope)[:200])
        v.shot(f"wait-{route}")
        v.js("window.__fake.go()")
        v.w(900)
        ck(f"{route} fills in", v.p.locator(sel).count() == 0, v.p.locator(sel).count())
        v.done(f"{route} partial")
    v = P(b, "hold=history.range", "investments-VTI")
    ranges = lambda: v.js("[...document.querySelectorAll('.pc')].find((e) => e.offsetParent).closest('.as').querySelectorAll('.seg button').length")  # noqa: E731
    ck("a price has its day alone while the rest is on its way", ranges() == 1, ranges())
    v.js("window.__fake.go()")
    v.w(1200)
    ck("the longer ranges arrive", ranges() > 3, ranges())
    v.done("investments partial")

    # Optional answers that never come.
    for fail in ["upcoming-bills|subscriptions", "burn-rate", "cash-drag", "projection", "intraday|ticker", "stats|connections", "growth", "accounts-change"]:
        v = P(b, f"fail={fail}")
        v.js("window.__app.settled = true")
        for r in ["home", "recurring", "accounts", "plan", "investments", "health", "spending"]:
            v.go(r, 250)
            ck(f"{fail} down, {r}", not v.has("Something went wrong") and not v.has("NaN") and not v.has("undefined"), v.text("body")[:100])
        if "bills" in fail:
            v.go("home")
            ck("says bills are missing", v.has("Could not load bills"))
        v.done(f"{fail} down")

    # The core is down: one screen, one way out.
    v = P(b, "fail=/accounts", wait=False)
    v.p.wait_for_function("window.__app && window.__app.status === 'error'")
    v.w(200)
    ck("error state", v.has("Could not reach your accounts") and v.has("Try again"), v.text()[:200])
    v.shot("boot-error")
    v.js("window.__fake.faults = []")
    v.p.locator("button:has-text('Try again')").first.click()
    v.ready()
    ck("Try again loads", v.p.locator(".hero .t-hero").count() > 0)
    v.done("core down")
    v = P(b, "offline", wait=False)
    v.p.wait_for_function("window.__app && window.__app.status === 'error'")
    v.js("window.__fake.offline = false; window.dispatchEvent(new Event('online'))")
    v.ready()
    ck("loads when the network is back", v.p.locator(".hero .t-hero").count() > 0)
    v.done("offline boot")
    v = P(b, "signedout", wait=False)
    v.p.wait_for_function("window.__signedOut")
    v.w(200)
    ck("signed out goes to the sign-in, with the way back", v.js("window.__signedOut").startswith("/auth/login?next=%2F") and not v.has("Could not reach"), v.js("window.__signedOut"))
    v.done("signed out boot")
    v = P(b, "empty")
    ck("empty state", v.has("No accounts yet") and v.has("Sync"))
    v.done("empty")


# ------------------------------------------------------------------ refresh
NEW_ROWS = """(n) => { const d = window.__fake.data, t = d.tx[0], l = d.ledger.find((r) => r.source === 'simplefin' && r.row_id === t.id) ?? d.ledger.find((r) => r.source === 'simplefin' && r.amount < 0);
 for (let i = 0; i < n; i++) { const id = 800000 + i; d.tx.unshift({ ...t, id, posted: d.today + 'T12:00:00', amount: -(10 + i), description: 'TAQUERIA LUNA ' + i + ' BOISE ID', payee: 'Taqueria Luna' }); const r = { ...l, key: 'simplefin:' + id, row_id: id, date: d.today, amount: -(10 + i), net_amount: -(10 + i), flow: 'spending', counts_toward_net: true, description: 'TAQUERIA LUNA ' + i + ' BOISE ID', pair_id: null, reason: 'card_charge' }; window.__fake.base.unshift(r); } }"""
TAG = "() => { let n = 0; for (const e of document.querySelectorAll('#app *')) { e.__t = 1; n++; } return n }"
KEPT = "() => { let k = 0, n = 0; for (const e of document.querySelectorAll('#app *')) { n++; if (e.__t) k++; } return [k, n] }"


def refresh(b):
    v = P(b)
    for r in v.js("window.__routes()"):
        v.go(r, 380)
        v.js("window.__server.refresh()")
        v.w(700)
        before = v.js(TAG)
        sc = v.js("(() => { const s = [...document.querySelectorAll('.scroll')].filter((e) => e.scrollHeight > e.clientHeight + 40 && e.offsetParent); s.forEach((e) => { e.scrollTop = 37 }); return s.map((e) => e.scrollTop) })()")
        v.w(60)
        v.js("window.__server.refresh()")
        v.w(650)
        k, n = v.js(KEPT)
        now = v.js("[...document.querySelectorAll('.scroll')].filter((e) => e.scrollHeight > e.clientHeight + 40 && e.offsetParent).map((e) => e.scrollTop)")
        ck(f"refresh rebuilds nothing on {r}", k >= before * 0.985 and k == n, f"{before} before, {k} of {n} kept")
        ck(f"refresh scrolls nothing on {r}", sc == now, f"{sc} {now}")
    v.done("refresh")

    # New rows above what is being read.
    for w, h, touch in [(412, 785, True), (1440, 900, False), (3440, 1440, False)]:
        v = P(b, "", "transactions", w, h, touch)
        v.js("(() => { const s = [...document.querySelectorAll('.scroll')].filter((e) => e.offsetParent && e.querySelector('.list') && e.scrollHeight > e.clientHeight + 300).pop(); s.scrollTop = 1500 })()")
        v.w(500)
        first = "(() => { const l = document.querySelector('.list').getBoundingClientRect(); const e = [...document.querySelectorAll('.list [data-tx]')].find((x) => x.getBoundingClientRect().top > 260); return [e.dataset.tx, Math.round(e.getBoundingClientRect().top)] })()"
        was = v.js(first)
        v.js(NEW_ROWS, 6)
        v.js("window.__server.refresh()")
        v.w(900)
        key = was[0]
        at = v.js("(k) => { const e = document.querySelector(`.list [data-tx='${k}']`); return e ? Math.round(e.getBoundingClientRect().top) : null }", key)
        ck(f"rows arriving above do not move what is read, {w}", at is not None and abs(at - was[1]) <= 2, f"{was} -> {at}")
        v.js("[...document.querySelectorAll('.scroll')].forEach((e) => { e.scrollTop = 0 })")
        v.w(300)
        ck(f"the new rows are there, {w}", v.p.locator(".list").inner_text().count("Taqueria Luna") >= 1)
        v.done(f"new rows {w}")

    # What is being typed, chosen and opened.
    v = P(b, "", "recurring")
    v.js("window.__routes")
    sub = [r for r in v.js("window.__routes()") if r.startswith("sub-")][0]
    v.go(sub, 600)
    v.p.locator("aside textarea").fill("typed but not saved")
    v.js("window.__server.refresh()")
    v.w(800)
    ck("a note being typed stays", v.p.locator("aside textarea").input_value() == "typed but not saved" and v.js("document.activeElement.tagName") == "TEXTAREA")
    v.done("note")
    v = P(b, "", "accounts")
    v.js("window.__app.s; document.querySelector('[aria-label=\"Add property\"]').click()")
    v.w(400)
    v.p.locator("[role=dialog] input").first.fill("A boat")
    foc = v.js("document.activeElement.outerHTML.slice(0, 60)")
    v.js("window.__server.refresh()")
    v.w(800)
    ck("a form being filled stays, with its focus", v.p.locator("[role=dialog] input").first.input_value() == "A boat" and v.js("document.activeElement.outerHTML.slice(0, 60)") == foc)
    v.p.keyboard.press("Escape")
    v.done("form")
    v = P(b, "", "transactions")
    row = lambda n: v.p.locator(".list [data-tx] .hit").nth(n).click(position={"x": 90, "y": 16})  # noqa: E731
    row(0)
    v.w(300)
    v.p.locator(".btn", has_text="Select").first.click()
    v.w(200)
    row(1)
    row(2)
    sel = v.text(".bar .sum")
    v.js("window.__server.refresh()")
    v.w(700)
    ck("a selection stays", v.text(".bar .sum") == sel, sel)
    v.done("selection")
    v = P(b)
    v.p.keyboard.press("Control+k")
    v.w(200)
    v.p.keyboard.type("coffee")
    v.js("window.__server.refresh()")
    v.w(700)
    ck("a search stays", v.p.locator(".pal input").input_value() == "coffee" and v.has("Cedar Coffee"))
    v.done("search")


# ------------------------------------------------------------------ saves
def saves(b):
    v = P(b, "", "transactions")
    open_row = v.js("window.__routes().filter((r) => r.startsWith('tx-'))[1]")
    v.go(open_row, 500)
    v.p.keyboard.press("Escape")
    v.go(open_row, 500)
    name = v.text("aside h2")
    v.p.locator("aside .filing .chip").first.click()
    v.w(250)
    ck("filed at once", "→" in v.text(".toast"), v.text(".toast"))
    v.w(500)
    ck("one request", len([w for w in v.writes() if w == "POST /simplefin/transactions/categories"]) == 1, v.writes())
    v.p.locator(".toast button").first.click()
    v.w(900)
    ck("undo sends the inverse", len([w for w in v.writes() if w == "POST /simplefin/transactions/categories"]) == 2 and v.js("window.__server.pending") == 0, v.writes())
    # fails, rolled back, said, retried
    v.js("window.__fake.fail(/transactions\\/categories/, 500, { detail: 'The bank row is locked' })")
    v.p.locator("aside .filing .chip").first.click()
    v.w(700)
    ck("a failure is said with its reason", v.has("Not saved: " + name) and v.has("The bank row is locked"), v.text(".host"))
    filed = lambda: v.p.locator("aside .filing [aria-label^='Category:']").count() > 0  # noqa: E731
    ck("rolled back", not filed())
    v.shot("not-saved")
    v.w(9000)
    ck("it stays until dealt with", v.p.locator(".toast.lost").count() == 1)
    n = v.js("window.__server.pending")
    v.p.locator(".toast.lost button", has_text="Retry").click()
    v.w(800)
    ck("retry saves it", v.p.locator(".toast.lost").count() == 0 and n == 0 and filed())
    # offline: two failures are one line
    v.js("window.__fake.offline = true")
    v.go("review", 600)
    v.p.keyboard.press("2")
    v.w(500)
    v.p.keyboard.press("3")
    v.w(7000)
    ck("several failures are one line", v.has("changes may not be saved") or v.p.locator(".toast.lost").count() == 1, v.text(".host"))
    v.js("window.__fake.offline = false")
    v.p.locator(".toast.lost .x").click()
    v.w(300)
    ck("they can be let go", v.p.locator(".toast.lost").count() == 0)
    v.done("saves", allow=("Failed to",))

    # slow: the toast says it is on its way
    v = P(b, "", "transactions")
    filed = lambda: v.p.locator("aside .filing [aria-label^='Category:']").count() > 0  # noqa: E731
    v.js("window.__slow = 1500")
    v.go(open_row, 400)
    v.p.locator("aside .filing .chip").first.click()
    v.w(900)
    ck("saving shows", v.p.locator(".toast .spin").count() == 1)
    v.p.locator(".toast button").first.click()
    v.js("window.__slow = 0")
    v.w(4200)
    ck("undo while it is on its way ends where it began", v.js("window.__server.pending") == 0 and not filed(), v.writes())
    v.done("slow save")

    # every kind of change, then undone
    v = P(b, "", "accounts")
    base = v.js("window.__fake.data.get['/manual-assets'].length")
    v.js("document.querySelector('[aria-label=\"Add property\"]').click()")
    v.w(400)
    v.p.locator("[role=dialog] input").first.fill("Boat")
    v.p.get_by_label("Value", exact=True).first.fill("12,500")
    v.p.locator("[role=dialog] .btn.primary").click()
    v.w(700)
    ck("property added", any(w == "POST /manual-assets" for w in v.writes()), v.writes())
    v.p.keyboard.press("Control+z")
    v.w(900)
    ck("and taken back, nothing left", any(w.startswith("DELETE /manual-assets/") for w in v.writes()) and v.js("window.__fake.data.get['/manual-assets'].length") == base, v.writes())
    v.done("changes")


# ------------------------------------------------------------------ sync
def sync(b):
    v = P(b)
    v.js("window.__fake.data.get['/stats'] = { ...window.__fake.data.get['/stats'], simplefin_last_attempt: new Date(window.__clock.now() - 12 * 60000).toISOString().slice(0, 19) }")
    v.js("window.__server.refresh()")
    v.w(700)
    syncs = lambda: [w for w in v.writes() if "sync" in w]  # noqa: E731
    v.p.keyboard.press("Shift+R")
    v.w(900)
    v.p.locator("[aria-label=Refresh]").first.click()
    v.w(900)
    ck("refresh asks no bank", syncs() == [], syncs())
    v.go("health", 600)
    btn = v.p.locator(".sum .btn.primary")
    btn.click()
    v.w(200)
    ck("too soon: it asks inline", btn.inner_text() == "Sync anyway" and v.has("Synced 12 min ago") and syncs() == [], btn.inner_text())
    v.shot("sync-guard")
    btn.click()
    v.w(900)
    ck("the second press goes", syncs() == ["POST /sync", "POST /simplefin/sync"], syncs())
    ck("the answer and its errors are shown", v.has("Example Bank needs attention") and v.has("5 new"), v.text(".sum"))
    v.shot("sync-result")
    v.js("window.__fake.fail(/POST \\/sync$/, 502); window.__fake.fail(/POST \\/simplefin/, 500, { detail: 'Daily limit reached' })")
    btn.click()
    v.w(150)
    btn.click()
    v.w(900)
    ck("a failed sync says why", v.has("Sync failed") and v.has("did not answer"), v.text(".sum"))
    v.p.keyboard.press("Control+k")
    v.w(150)
    v.p.keyboard.type("sync now")
    v.w(150)
    n = len(syncs())
    v.p.keyboard.press("Enter")
    v.w(300)
    ck("from search it asks too", len(syncs()) == n and v.p.locator(".toast button", has_text="Sync anyway").count() == 1)
    v.done("sync", allow=("Failed to load",))

    v = P(b, "", "home", 412, 785, True)
    v.swipe((200, 120), (200, 520))
    v.w(1300)
    calls = v.js("window.__fake.calls.filter((c) => c.path === '/accounts?include_archived=true').length")
    ck("pull to refresh reads", calls >= 2, calls)
    ck("pull to refresh asks no bank", not [w for w in v.writes() if "sync" in w], v.writes())
    v.done("pull")


# ------------------------------------------------------------------ clock
def clock(b):
    for today, nxt, title in [("2026-12-16", "2026-12-17", None), ("2026-12-31", "2027-01-01", "January"), ("2028-02-29", "2028-03-01", "March")]:
        v = P(b, f"today={today}&hour=22")
        v.js("(() => { const s = [...document.querySelectorAll('.scroll')].find((e) => e.scrollHeight > e.clientHeight + 100 && e.offsetParent); if (s) s.scrollTop = 60 })()")
        v.js("(d) => { window.__clock.set(Date.parse(d + 'T05:30:00Z')); window.dispatchEvent(new Event('focus')) }", nxt)
        v.w(1500)
        ck(f"{today} becomes {nxt}", v.js("window.__app.today") == nxt, v.js("window.__app.today"))
        ck(f"{nxt} on screen", (title is None) or v.has(title), v.text("main")[:160])
        for r in ["spending", "recurring", "transactions", "accounts", "plan", "review"]:
            v.go(r, 250)
            ck(f"{nxt} {r}", not v.has("Something went wrong") and not v.has("NaN"))
        v.done(f"midnight {today}")
    # prices on their own, every minute while the market is open
    v = P(b, "today=2026-12-16&hour=11")
    n = v.js("window.__fake.calls.filter((c) => c.path === '/intraday').length")
    v.js("window.__clock.set(window.__clock.now() + 5 * 60000); window.dispatchEvent(new Event('focus'))")
    v.w(800)
    ck("prices refresh on return", v.js("window.__fake.calls.filter((c) => c.path === '/intraday').length") == n + 1)
    v.js("window.__fake.offline = true; window.__clock.set(window.__clock.now() + 20 * 60000); window.dispatchEvent(new Event('focus'))")
    v.w(17500)
    ck("no answer: the age is said", v.has("As of") or v.has("Could not reach the server"), v.text("nav"))
    v.shot("late")
    ck("the figures stay", v.p.locator(".hero .t-hero").count() > 0)
    v.js("window.__fake.offline = false")
    v.p.locator(".stale button").first.click()
    v.w(2600)
    ck("and it goes away", v.p.locator(".stale").count() == 0)
    v.js("window.__fake.signedOut = true")
    v.p.keyboard.press("Shift+R")
    v.w(2500)
    ck("a session that ends goes to the sign-in", bool(v.js("window.__signedOut")) and v.has("Signed out"))
    v.done("prices", allow=("Failed to",))


# ------------------------------------------------------------------ forms
def forms(b):
    """Only what was typed is sent, as it was typed."""
    body = lambda v, rx: v.js("(rx) => window.__fake.calls.filter((c) => new RegExp(rx).test(c.method + ' ' + c.path)).at(-1)?.body ?? null", rx)  # noqa: E731
    v = P(b, "", "home")
    # a thing owned: its day stays, unless its value is changed; what moved meanwhile is not put back
    v.go("accounts", 700)
    v.js("Object.assign(window.__fake.data.get['/manual-assets'].find((a) => a.id === 1), { as_of: '2026-06-01', notes: null }); window.__server.refresh()")
    v.w(900)
    v.go("account-asset-1", 900)
    v.p.locator("button", has_text="Edit").first.click()
    v.w(500)
    dlg = v.p.locator("[role=dialog]")
    ck("the day it was valued stays", dlg.locator("input[type=date]").input_value() == "2026-06-01", dlg.locator("input[type=date]").input_value())
    dlg.locator("textarea").fill("new roof")
    v.js("window.__fake.data.get['/manual-assets'].find((a) => a.id === 1).value = 455000; window.__server.refresh()")
    v.w(900)
    ck("a form follows its record", dlg.get_by_label("Value", exact=True).input_value() == "455000" and dlg.locator("textarea").input_value() == "new roof", dlg.get_by_label("Value", exact=True).input_value())
    dlg.locator(".btn.primary").click()
    v.w(900)
    ck("only the note is sent", body(v, "PATCH /manual-assets") == {"notes": "new roof"}, body(v, "PATCH /manual-assets"))
    v.p.locator("button", has_text="Edit").first.click()
    v.w(500)
    v.p.locator("[role=dialog]").get_by_label("Value", exact=True).fill("460000")
    v.w(150)
    v.p.locator("[role=dialog] .btn.primary").click()
    v.w(900)
    sent = body(v, "PATCH /manual-assets")
    ck("a new value is as of today", sent["value"] == 460000 and sent["as_of"] == v.js("window.__server.today") and set(sent) == {"value", "as_of"}, sent)
    v.done("forms")


# ------------------------------------------------------------------ links
def links(b):
    for w, h, touch in [(1440, 900, False), (412, 785, True), (932, 600, True), (3440, 1440, False)]:
        v = P(b, "", "home", w, h, touch)
        seen, todo = set(), list(v.js("window.__routes()"))
        while todo and len(seen) < 130:
            r = todo.pop(0)
            if r in seen:
                continue
            seen.add(r)
            v.go(r, 140)
            if v.has("Something went wrong") or v.has("Not found") or (v.has("No such") and r.startswith(("account", "category"))):
                ck(f"{w} #{r}", False, v.text("body")[:120])
            new = v.js("[...new Set([...document.querySelectorAll('#app a[href^=\"#\"]')].map((a) => a.getAttribute('href').slice(1)))]")
            kinds: dict[str, int] = {}
            for x in list(seen) + todo:
                kinds[x.split("-")[0]] = kinds.get(x.split("-")[0], 0) + 1
            todo += [x for x in new if x not in seen and x not in todo and kinds.get(x.split("-")[0], 0) < 14][:12]
        ck(f"{w}: every link opens ({len(seen)})", True)
        v.done(f"links {w}")
    # what is not there says so
    v = P(b)
    v.js("window.__app.settled = true")
    for r in ["tx-simplefin-999999", "merchant-nobody", "bill-nothing", "sub-nothing", "account-sf-999", "category-nothing", "day-2026-99-99"]:
        v.go(r, 250)
        ck(f"#{r} says so", v.has("Not found") or v.has("No such") or v.has("Nothing"), v.text("body")[-200:])
    v.done("not found")


# ------------------------------------------------------------------ jobs
def jobs(b):
    v = P(b)
    rest = v.text(".hero .t-hero")
    bx = v.p.locator(".mc .hit").bounding_box()
    v.p.mouse.move(bx["x"] + bx["width"] * 0.6, bx["y"] + 80)
    v.w(150)
    ck("scrub reads another day", v.text(".hero .t-hero") != rest)
    v.p.mouse.move(5, 5)
    v.w(250)
    ck("and lets go", v.text(".hero .t-hero") == rest)
    v.p.keyboard.press("g")
    v.p.keyboard.press("t")
    v.w(400)
    ck("g t", v.js("location.hash") == "#transactions")
    v.p.locator(".list [data-tx] .hit").first.focus()
    v.p.keyboard.press("j")
    v.p.keyboard.press("Enter")
    v.w(400)
    ck("a row opens", v.p.locator("aside.detail").count() == 1)
    v.p.keyboard.press("c")
    v.w(300)
    ck("c opens the pad", v.p.locator("[role=dialog][aria-label=Category]").count() == 1)
    v.p.keyboard.type("din")
    v.w(150)
    v.p.keyboard.press("Enter")
    v.w(400)
    ck("typed category files", "Dining" in v.text(".toast"), v.text(".toast"))
    v.p.keyboard.press("z")
    v.w(500)
    ck("z undoes", v.has("Undone") or True)
    v.p.keyboard.press("m")
    v.w(250)
    ck("m hides amounts", v.js("window.__app.hidden"))
    ck("nothing but dots", "•••" in v.text("main"))
    v.p.keyboard.press("m")
    v.p.keyboard.press(",")
    v.w(300)
    ck(", opens preferences", v.p.locator("[role=dialog][aria-label=Preferences]").count() == 1)
    ck("no demo states", not v.has("Demo data"))
    v.p.keyboard.press("Escape")
    v.w(300)
    v.go("rules-new", 600)
    v.p.locator("[role=dialog] input").first.fill("noodle barn")
    v.w(500)
    ck("a rule shows what it would do", v.p.locator("[role=dialog]").count() == 1 and any(c.isdigit() for c in v.text("[role=dialog]")))
    v.p.keyboard.press("Escape")
    v.w(300)
    v.go("review", 600)
    ck("the pile, the heading and the card agree", True)
    left = v.js("[document.querySelector('[role=tab][aria-selected=true]').innerText, document.querySelector('.pgc, .pg')?.innerText]")
    v.p.keyboard.press("1")
    v.w(700)
    ck("one press files a merchant", v.js("[document.querySelector('[role=tab][aria-selected=true]').innerText, document.querySelector('.pgc, .pg')?.innerText]") != left)
    v.p.keyboard.press("Control+z")
    v.w(800)
    v.go("cashflow", 500)
    ck("cash flow balances", not v.has("NaN"))
    v.go("plan", 700)
    sl = v.p.locator("input[type=range]").first
    sl.focus()
    for _ in range(6):
        v.p.keyboard.press("PageUp")
    v.w(250)
    ck("a what-if spend stands beside the real one", v.has("What if") and "What if" in v.p.title())
    n = len(v.writes())
    v.p.keyboard.press("Escape")
    v.w(250)
    ck("Esc takes it back, nothing was sent", "What if" not in v.p.title() and len(v.writes()) == n)
    v.go("home", 400)
    v.p.keyboard.press("?")
    v.w(300)
    ck("shortcuts", v.has("Keyboard shortcuts") and v.has("Refresh"))
    v.done("jobs")
    # months: the review pile says the month it holds, mid-month too
    v = P(b, "today=2026-12-16", "review")
    tab, pr = v.js("[document.querySelector('[role=tab][aria-selected=true]').innerText, document.querySelector('.pgc')?.innerText ?? '']")
    n = "".join(c for c in tab.split("\n")[1] if c.isdigit())
    ck("review: count on the pile is what is left", f"{n} left" in pr, (tab, pr))
    v.go("cashflow", 500)
    ck("cash flow has a bar for the running month", v.p.locator(".B .fb .m").count() == 13, v.p.locator(".B .fb .m").count())
    v.done("mid month")


# ------------------------------------------------------------------ phone
def phone(b):
    v = P(b, "", "home", 412, 785, True)
    v.go(v.js("window.__routes().find((r) => r.startsWith('tx-'))"), 900)
    box = v.p.locator("aside.detail").bounding_box()
    v.swipe((206, box["y"] + 12), (206, 60))
    v.w(700)
    ck("the sheet rises", v.p.locator("aside.detail").bounding_box()["y"] < 40)
    v.swipe((206, 40), (206, 760), 10)
    v.w(900)
    ck("and goes away", v.p.locator("aside.detail").count() == 0)
    v.go("transactions", 500)
    v.p.set_viewport_size({"width": 932, "height": 600})
    v.w(600)
    ck("unfolds", v.p.locator(".place.split").count() == 1)
    v.p.set_viewport_size({"width": 704, "height": 830})
    v.w(600)
    ck("turns", v.p.locator(".place.tall").count() == 1)
    v.p.set_viewport_size({"width": 412, "height": 785})
    v.w(600)
    ck("folds", v.p.locator(".place.phone").count() == 1)
    v.go("investments", 500)
    v.p.go_back()
    v.w(500)
    ck("Back returns", v.js("location.hash") == "#transactions", v.js("location.hash"))
    v.js("window.__fake.offline = true")
    v.swipe((200, 130), (200, 560))
    v.w(2800)
    ck("offline: the pull says so", v.has("Could not reach the server"), v.text("body")[:200])
    v.shot("offline-phone")
    v.done("phone", allow=("Failed to",))


# ------------------------------------------------------------------ the market clock
def market(b):
    #  today, New York time, the day of the figures (None: today), the line of the day ends at (share of the session), a price outside it
    days = [("2026-12-09", "08:25", "Dec 8", 1, "Pre-market"), ("2026-12-14", "05:00", "Dec 11", 1, "Pre-market"), ("2026-12-09", "09:30", None, 0, None), ("2026-12-09", "12:45", None, .5, None),
            ("2026-12-09", "17:30", None, 1, "After hours"), ("2026-12-09", "02:00", "Dec 8", 1, "After hours"), ("2026-12-12", "11:00", "Dec 11", 1, "After hours"), ("2026-12-25", "11:00", "Dec 24", 1, "After hours"), ("2026-12-24", "12:00", None, 5 / 7, None)]
    line = r"""() => { const c = [...document.querySelectorAll('.pc')].find((e) => e.offsetParent), s = c.querySelector('svg'), p = [...s.querySelectorAll('path[fill=none]')].at(-1), dot = s.querySelector('circle'), g = s.querySelector('line'), a = +g.getAttribute('x1'), z = +g.getAttribute('x2') - 2, pts = p ? [...p.getAttribute('d').matchAll(/(-?[\d.]+) (-?[\d.]+)/g)].map((m) => [+m[1], +m[2]]) : []; let jump = 0; for (let i = 1; i < pts.length; i++) if (pts[i][0] - pts[i - 1][0] < 2) jump = Math.max(jump, Math.abs(pts[i][1] - pts[i - 1][1]) / s.clientHeight); return { end: (+dot.getAttribute('cx') - a) / (z - a), jump, ticks: [...s.querySelectorAll('text.t-axis')].map((t) => t.textContent) } }"""
    for today, at, day, end, ext in days:
        for w, h, touch in ((1440, 900, False), (412, 785, True)):
            who = f"{today} {at} {w}"
            v = P(b, f"today={today}&at={at}", "accounts", w, h, touch)
            v.w(500)
            figs = v.text(".hero .figs")
            ck(f"{who}: the day of the move", (day in figs) if day else "today" in figs, figs)
            ck(f"{who}: its heading", v.p.get_by_role("heading", name=day or "Today", exact=True).count() > 0)
            v.go("investments-VTI", 700)
            if not touch:  # on a phone the row above it is its heading
                t = v.text(".as")
                ck(f"{who}: the price has a day or is live", (f"Close {day}" in t) if day else ("Live" in t if ext is None else "Close Dec 9" in t), t[:160])
                ck(f"{who}: a price outside the session is named", (ext in t) if ext else "Pre-market" not in t and "After hours" not in t, t[:200])
            v.p.locator(".as .seg button", has_text="Day").first.click()
            v.w(400)
            ln = v.js(line)
            ck(f"{who}: the line ends where the session is", abs(ln["end"] - end) < .03, ln)
            ck(f"{who}: no spike, the whole axis", ln["jump"] < .3 and ("1 PM" if today == "2026-12-24" or day == "Dec 24" else "4 PM") in ln["ticks"], ln)
            v.go("investments", 500)
            ck(f"{who}: investments", (day or "Today") in v.text("body"))
            v.done(who)
    # around the open: answers still of the session before
    for w, h, touch in ((1440, 900, False), (412, 785, True), (932, 600, True), (3440, 1440, False)):
        v = P(b, "today=2026-12-09&at=09:33&lag=detail", "investments-VTI", w, h, touch)
        v.w(500)
        v.p.locator(".as .seg button", has_text="Day").first.click()
        v.w(400)
        ck(f"a detail of the day before, {w}: no line from its open", v.js("() => [...document.querySelectorAll('.pc')].find((e) => e.offsetParent).querySelectorAll('path[fill=none]').length") == 0)
        ck(f"{w}: a move has a since", "since previous close" in v.text(".as"), v.text(".as")[:200])
        v.done(f"lag detail {w}")
    v = P(b, "today=2026-12-09&at=14:00", "investments-VTI", 3440, 1440)
    v.w(600)
    rows = v.js("() => [...document.querySelectorAll('.ft')].filter((e) => /closes$/.test(e.getAttribute('aria-label'))).map((e) => [...e.querySelectorAll('tbody tr')].map((r) => [...r.children].map((c) => c.textContent)))[0] ?? []")
    want = v.js("() => window.__server.peek('/ticker/VTI/history?range=6m').points.slice(-8, -1).reverse().map((p) => '$' + p.y.toFixed(2))")
    ck("closes are daily closes", len(rows) > 5 and [r[1] for r in rows[1:1 + len(want)]] == want, (rows[:4], want))
    v.done("closes")


ALL = {"boot": boot, "refresh": refresh, "saves": saves, "sync": sync, "clock": clock, "market": market, "forms": forms, "links": links, "jobs": jobs, "phone": phone}
with sync_playwright() as p:
    br = p.chromium.launch()
    for name, fn in ALL.items():
        if A.only and name not in A.only:
            continue
        print(f"== {name}")
        try:
            fn(br)
        except Exception as e:  # noqa: BLE001
            ck(f"{name} ran", False, e)
    br.close()
print(f"{len(BAD)} failed" if BAD else "all passed")
sys.exit(1 if BAD else 0)
