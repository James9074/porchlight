#!/usr/bin/env python3
"""Screens of Porchlight on made-up data: device x route x theme, with a report of what looks broken.

    (cd ui && npm run build:demo)
    python ui/tools/shots.py --out /tmp/shots [--only phone,ultrawide] [--theme light|dark|both]
        [--routes home,spending] [--query 'today=2031-03-02'] [--dist DIR] [--axe axe.min.js] [--all] [--no-shot]
    python ui/tools/shots.py --url http://127.0.0.1:8000 ...     # a running server instead

Needs Playwright with Chromium. Checks: console and page errors, requests that leave the host, horizontal overflow, clipped or off-screen
text, text under 11 px, touch targets under 40 px, WCAG A/AA (with --axe). Exit code 1 when anything is found.
"""
import argparse
import http.server
import json
import pathlib
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

DIST = pathlib.Path(__file__).resolve().parents[1] / "dist-demo"
DEV = {
    "phone": dict(w=412, h=785, dpr=2.625, touch=True), "phone-small": dict(w=360, h=700, dpr=2, touch=True),
    "cover": dict(w=475, h=640, dpr=2.625, touch=True), "cover-small": dict(w=416, h=560, dpr=3, touch=True),
    "fold": dict(w=932, h=600, dpr=2.625, touch=True), "fold-small": dict(w=816, h=510, dpr=3, touch=True),
    "fold-tall": dict(w=704, h=830, dpr=2.625, touch=True), "tablet": dict(w=749, h=720, dpr=2.625, touch=True),
    "laptop": dict(w=1440, h=900, dpr=1, touch=False), "desktop": dict(w=1920, h=1080, dpr=1, touch=False),
    "ultrawide": dict(w=3440, h=1440, dpr=1, touch=False), "ultrawide-small": dict(w=2560, h=1080, dpr=1, touch=False), "ultrawide-32-9": dict(w=5120, h=1440, dpr=1, touch=False),
}
PLACES = "home transactions spending recurring accounts cashflow investments plan review rules health".split()
CORE = ["phone", "cover", "fold", "fold-tall", "laptop", "ultrawide"]
PROBE = r"""() => { const R={overflowX:0,clipped:[],small:[],offscreen:[],lowtext:[]}; const de=document.documentElement, z=parseFloat(getComputedStyle(de).zoom)||1; R.overflowX=Math.max(0,Math.floor(Math.max(de.scrollWidth,document.body.scrollWidth)-innerWidth/z-1));
 const vis=e=>{const s=getComputedStyle(e);if(s.visibility==='hidden'||s.display==='none'||+s.opacity===0)return false;const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth};
 const inScroller=e=>{for(let p=e.parentElement;p;p=p.parentElement){const s=getComputedStyle(p);if(/(auto|scroll)/.test(s.overflowX)&&p.scrollWidth>p.clientWidth+1)return true}return false};
 for(const e of document.querySelectorAll('body *')){ if(!vis(e))continue; const s=getComputedStyle(e); const own=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
  const r=e.getBoundingClientRect();
  if(own){ if(e.scrollWidth>e.clientWidth+1&&/(hidden|clip)/.test(s.overflowX)&&e.clientWidth>0) R.clipped.push([e.textContent.trim().slice(0,50),e.className&&String(e.className.baseVal??e.className).slice(0,40),e.scrollWidth-e.clientWidth]);
   if((r.right>innerWidth+1||r.left<-1)&&!inScroller(e)) R.offscreen.push([e.textContent.trim().slice(0,40),Math.round(r.left),Math.round(r.right)]);
   const fs=parseFloat(s.fontSize); if(fs<11) R.lowtext.push([e.textContent.trim().slice(0,30),fs]); }
  if(e.matches('button,a[href],input,select,[role=button],[role=tab],[role=option],[role=slider]')&&!e.closest('[inert]')){ if(r.height<40||r.width<40) R.small.push([(e.getAttribute('aria-label')||e.textContent||e.tagName).trim().slice(0,30),Math.round(r.width),Math.round(r.height)]) } }
 for(const k of ['clipped','small','offscreen','lowtext']) {R[k+'N']=R[k].length; R[k]=R[k].slice(0,12)} return R }"""
AXE = "axe.run(document,{resultTypes:['violations'],runOnly:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}).then(r=>r.violations.map(v=>({id:v.id,impact:v.impact,n:v.nodes.length,eg:v.nodes.slice(0,3).map(n=>n.html.slice(0,140)+' :: '+(n.any[0]?.message||'').slice(0,140))})))"


def settle(pg, ms: int) -> None:
    """Waits until nothing is drawn as loading any more (20 s at most), then for things to come to rest."""
    pg.wait_for_timeout(min(ms, 150))
    try:
        pg.wait_for_function("![...document.querySelectorAll('[aria-label=Loading],[aria-busy=true]')].some((e) => e.offsetParent)", timeout=20000)
    except Exception:  # noqa: BLE001
        pass
    pg.wait_for_timeout(ms)


def serve(dist: pathlib.Path):
    """The build as the backend serves it: / is the page, the rest its files."""
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def do_GET(self):
            p = self.path.split("?")[0]
            f = dist / (p.lstrip("/") or "index.html")
            if not f.is_file() or dist.resolve() not in f.resolve().parents:
                self.send_response(404)
                self.end_headers()
                return
            body = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".webmanifest": "application/manifest+json"}.get(f.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    class S(socketserver.ThreadingTCPServer):
        daemon_threads = True
        allow_reuse_address = True

    srv = S(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dist", type=pathlib.Path, default=DIST)
    ap.add_argument("--url")
    ap.add_argument("--out", required=True, type=pathlib.Path)
    ap.add_argument("--query", default="")
    ap.add_argument("--only")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--theme", default="both")
    ap.add_argument("--routes")
    ap.add_argument("--axe", type=pathlib.Path)
    ap.add_argument("--wait", type=int, default=700)
    ap.add_argument("--no-shot", action="store_true")
    ap.add_argument("--js", help="run in the page after it has loaded")
    ap.add_argument("--expect-error", default="", help="a console error with this text is wanted")
    a = ap.parse_args()
    srv = None
    if a.url:
        base = a.url
    else:
        srv, host = serve(a.dist)
        base = f"{host}/?fixture" + ("&" + a.query if a.query else "")
    origin = "/".join(base.split("/")[:3])
    devs = a.only.split(",") if a.only else list(DEV) if a.all else CORE
    themes = ["light", "dark"] if a.theme == "both" else [a.theme]
    axe = a.axe.read_text() if a.axe else None
    a.out.mkdir(parents=True, exist_ok=True)
    report = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        for d in devs:
            D = DEV[d]
            for th in themes:
                cx = b.new_context(viewport={"width": D["w"], "height": D["h"]}, device_scale_factor=D["dpr"] if D["touch"] else 1, has_touch=D["touch"], is_mobile=D["touch"], color_scheme=th, reduced_motion="reduce")
                pg = cx.new_page()
                errs: list[str] = []
                pg.on("console", lambda m: errs.append(m.text[:300]) if m.type == "error" and not (a.expect_error and a.expect_error in m.text) else None)
                pg.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)[:300]))
                pg.on("request", lambda r: errs.append("EXTERNAL " + r.url) if not r.url.startswith((origin, "data:", "blob:")) else None)
                pg.goto(base + "#home")
                settle(pg, a.wait + 900)
                routes = a.routes.split(",") if a.routes else pg.evaluate("(all) => (window.__routes ? window.__routes() : all)", PLACES)
                if a.js:
                    pg.evaluate(a.js)
                for rt in routes:
                    pg.evaluate("(h) => { location.hash = h }", rt)
                    settle(pg, a.wait)
                    if not a.no_shot:
                        pg.screenshot(path=str(a.out / f"{d}-{rt}-{th}.png"))
                    r = pg.evaluate(PROBE)
                    r.update(device=d, route=rt, theme=th, errors=errs[:])
                    errs.clear()
                    if not D["touch"]:
                        r["small"], r["smallN"] = [], 0
                    if axe and d in ("phone", "fold", "laptop", "ultrawide"):
                        pg.evaluate(axe)
                        r["axe"] = pg.evaluate(AXE)
                    report.append(r)
                cx.close()
        b.close()
    if srv:
        srv.shutdown()
    (a.out / "report.json").write_text(json.dumps(report, indent=1))
    bad = 0
    for r in report:
        issues = []
        if r["overflowX"] > 0:
            issues.append(f"OVERFLOW-X {r['overflowX']}px")
        if r["errors"]:
            issues.append("ERRORS " + str(r["errors"][:2]))
        for k, name in (("clipped", "clipped"), ("offscreen", "offscreen"), ("small", "small-targets"), ("lowtext", "<11px text")):
            if r[k + "N"]:
                issues.append(f"{name} {r[k + 'N']} e.g. {r[k][:3]}")
        for v in r.get("axe", []):
            issues.append(f"axe {v['id']}({v['impact']})x{v['n']} {v['eg'][:1]}")
        if issues:
            bad += 1
            print(f"[{r['device']} #{r['route']} {r['theme']}] " + " | ".join(issues))
    print(f"{len(report)} views, {bad} with findings -> {a.out}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
