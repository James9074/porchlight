#!/usr/bin/env python3
"""Opens everything there is: every place and page, and every detail that any row or link leads to, on a phone, a fold and an ultrawide.

    python ui/tools/every.py [--dist DIR] [--query twins]      the demo build (npm run build:demo)
    python ui/tools/every.py --url http://127.0.0.1:8000/      a local server
        [--only phone,fold,ultrawide] [--cap 60]     --cap: at most so many details of one kind (rows, shops, days: --cap-many)

Fails on a console or page error, a crash kept to its pane, a detail that is empty or not there, or text that is no figure (NaN,
undefined). It only opens and expands; it presses nothing that edits. Nothing is written.
"""
import argparse
import pathlib
import re
import sys
from collections import Counter

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from shots import DEV, DIST, serve  # noqa: E402

START = "home transactions spending recurring accounts cashflow investments plan review rules health category-uncategorized".split()
#  kinds that come in hundreds
MANY = {"tx", "merchant", "day", "event", "month"}
#  Lists that are cut short until asked; nothing here edits.
OPEN = r"""(async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms)), vis = (e) => e.offsetParent !== null && !e.closest('[inert]'), done = new WeakSet();
  for (let round = 0; round < 3; round++) {
    const more = [...document.querySelectorAll('button, summary')].filter((b) => vis(b) && !done.has(b) && !b.closest('[role=menu],nav,header') && (b.tagName === 'SUMMARY' || (b.getAttribute('aria-expanded') === 'false' && !b.getAttribute('aria-haspopup')) || /^(show )?(all|more)\b|\bmore$|^show (all|more)/i.test(b.innerText.trim())));
    if (!more.length) break;
    for (const b of more.slice(0, 12)) { done.add(b); if (!b.isConnected || !vis(b)) continue; const h = location.hash; b.click(); await wait(25); if (location.hash !== h) { history.back(); await wait(120); } if (document.querySelector('[role=dialog][aria-modal=true]:not(.pane)')) { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await wait(90); } }
  }
})()"""
LINKS = r"""() => [...new Set([...document.querySelectorAll('a[href*="#"]')].map((a) => a.getAttribute('href')).filter((h) => h.startsWith('#') && h.length > 1).map((h) => h.slice(1)))]"""
#  Rows that are buttons lead somewhere, too.
ROWS = r"""async (cap) => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms)), vis = (e) => e.offsetParent !== null && !e.closest('[inert]') && !e.disabled, out = new Set(), home = location.hash;
  const list = () => [...document.querySelectorAll('.place button[data-row], .pane .body button[data-row], main button.row, .B button.row, .detail button.row')].filter(vis);
  const n = list().length, step = Math.max(1, Math.ceil(n / cap));
  for (let i = 0; i < n; i += step) { const e = list()[i]; if (!e) continue; e.click(); await wait(30); if (location.hash !== home) { out.add(location.hash.slice(1)); history.back(); for (let k = 0; k < 20 && location.hash !== home; k++) await wait(20); if (location.hash !== home) { location.hash = home; await wait(60); } } else { const d = document.querySelector('[role=dialog][aria-modal=true]:not(.pane)'); if (d) { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await wait(80); } } }
  return [...out];
}"""
FIND = ["a", "e", "netflix", "cedar", "checking", "brokerage", "vti", "rule", "wagon", "plan"]
TEXT = r"""() => { const t = document.body.innerText, m = /.{0,24}(?:\bNaN\b|\bundefined\b|Infinity|\[object|Invalid Date).{0,24}/.exec(t), x = /Something went wrong|No longer here|Not found|Could not load/.exec(t); return { odd: m && m[0], gone: x && x[0] } }"""


def kind_of(hash_: str) -> str:
    return hash_.split("-", 1)[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dist", type=pathlib.Path, default=DIST)
    ap.add_argument("--url")
    ap.add_argument("--query", default="")
    ap.add_argument("--only", default="phone,fold,ultrawide")
    ap.add_argument("--cap", type=int, default=90)
    ap.add_argument("--cap-many", type=int, default=24)
    ap.add_argument("--wait", type=int, default=170)
    ap.add_argument("--quiet", action="store_true", help="say what kind of thing is wrong, without the text of the page (for real data)")
    a = ap.parse_args()
    if a.url:
        if not re.match(r"http://(127\.0\.0\.1|localhost):\d+/", a.url):
            sys.exit("only a server on this machine")
        base = a.url + ("?" + a.query if a.query else "")
    else:
        _srv, host = serve(a.dist)
        base = f"{host}/?fixture" + ("&" + a.query if a.query else "")
    bad: list[str] = []
    opened: Counter[str] = Counter()
    with sync_playwright() as p:
        b = p.chromium.launch()
        for d in a.only.split(","):
            D = DEV[d]
            cx = b.new_context(viewport={"width": D["w"], "height": D["h"]}, device_scale_factor=1, has_touch=D["touch"], is_mobile=D["touch"], reduced_motion="reduce")
            pg = cx.new_page()
            errs: list[str] = []
            #  a fund without a quote is asked about once
            pg.on("console", lambda m: errs.append(m.text[:300]) if m.type == "error" and not ("404" in m.text and "/ticker/" in (m.location or {}).get("url", "")) else None)
            pg.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)[:300]))
            writes: list[str] = []
            pg.on("request", lambda r: writes.append(f"{r.method} {r.url.split('/api')[-1]}") if r.method != "GET" and "/api/" in r.url and not r.url.endswith("/projection") else None)

            def fresh() -> None:
                pg.goto(base + "#home")
                pg.wait_for_function("document.body.innerText.length > 200 && !document.querySelector('[aria-busy=true],[aria-label=Loading]')", timeout=40000)
                pg.wait_for_timeout(900)

            def note(what: str) -> None:
                bad.append(f"[{d}] {what}")

            fresh()
            queue, seen, per = list(START), set(START), Counter()
            at = 0
            while at < len(queue):
                h = queue[at]
                at += 1
                pg.evaluate("(h) => { location.hash = h }", h)
                pg.wait_for_timeout(a.wait)
                place = "-" not in h
                try:
                    pg.evaluate(OPEN)
                    t = pg.evaluate(TEXT)
                    found = pg.evaluate(LINKS) + (pg.evaluate(ROWS, 40 if place else 8) if place or per[kind_of(h)] <= 4 else [])
                except Exception as e:  # noqa: BLE001
                    note(f"#{h} {str(e)[:160]}")
                    errs.clear()
                    fresh()
                    continue
                opened[kind_of(h)] += 1
                show = kind_of(h) if a.quiet else h
                if t["odd"]:
                    note(f"#{show} " + ("not a figure" if a.quiet else t["odd"]))
                if t["gone"]:
                    note(f"#{show} says {t['gone']}")
                if errs:
                    note(f"#{show} {errs[:2]}")
                    errs.clear()
                    fresh()
                if writes:
                    note(f"#{show} wrote {writes[:2]}")
                    writes.clear()
                for x in found:
                    k = kind_of(x)
                    if x in seen or (per[k] >= (a.cap_many if k in MANY else a.cap)):
                        continue
                    seen.add(x)
                    per[k] += 1
                    queue.append(x)
            # finding things: the palette, and the filter of the transactions
            if not D["touch"]:
                for q in FIND:
                    try:
                        pg.evaluate("location.hash = 'home'")
                        pg.wait_for_timeout(a.wait)
                        pg.keyboard.press("Control+k")
                        pg.wait_for_timeout(150)
                        pg.keyboard.type(q)
                        pg.wait_for_timeout(250)
                        pg.keyboard.press("Escape")
                        pg.wait_for_timeout(120)
                    except Exception as e:  # noqa: BLE001
                        note(f"palette {str(e)[:120]}")
                    if errs:
                        note(f"palette {'' if a.quiet else q} {errs[:2]}")
                        errs.clear()
                        fresh()
            pg.evaluate("location.hash = 'transactions'")
            pg.wait_for_timeout(500)
            box = pg.locator("input[type=search]:visible, input[placeholder*=Find]:visible, input[placeholder*=Search]:visible, input[aria-label*=Find]:visible")
            if not box.count():
                b1 = pg.get_by_role("button", name=re.compile("^(search|find)", re.I))
                if b1.count():
                    b1.first.click()
                    pg.wait_for_timeout(300)
            if box.count():
                for q in ("cedar cedar", "dining dining over:10 over:10 not:cedar", "2026 2026"):
                    box.first.fill(q)
                    pg.wait_for_timeout(350)
                    if errs or pg.evaluate(TEXT)["gone"] == "Something went wrong":
                        note(f"find {q} {errs[:2]}")
                        errs.clear()
            print(f"{d}: {at} opened", flush=True)
            cx.close()
        b.close()
    for x in bad[:60]:
        print("FAIL", x)
    print(f"{sum(opened.values())} opened ({', '.join(f'{k} {n}' for k, n in opened.most_common())}), {len(bad)} findings")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
