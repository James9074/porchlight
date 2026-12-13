"""Zillow home-value scraper.

Fetches a Zillow home-details page with a real-browser UA, pulls the
Zestimate out of the embedded NEXT_DATA JSON, with a regex fallback on the
rendered HTML.

Zillow's markup shifts occasionally; both paths are best-effort. When both
fail we raise `ScrapeError` rather than writing a suspicious value.
"""
from __future__ import annotations
import json
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

import httpx

CHROME_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_HEADERS = {
    "User-Agent": CHROME_UA,
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Upgrade-Insecure-Requests": "1",
}


class ScrapeError(RuntimeError):
    """Raised when we can't extract a value from the page."""


@dataclass
class ScrapeResult:
    value: float
    source: str  # 'next_data' | 'regex'


def is_zillow_url(url: str) -> bool:
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
    except Exception:
        return False
    # Dot boundary: a bare endswith("zillow.com") also matched notzillow.com.
    return p.scheme == "https" and (host == "zillow.com" or host.endswith(".zillow.com"))


def _refuse_off_zillow(request: httpx.Request) -> None:
    # Runs before every hop, redirects included, so a redirect can't take the
    # server's GET off Zillow (checking resp.url afterwards is too late).
    if not is_zillow_url(str(request.url)):
        raise ScrapeError(f"Refusing non-Zillow URL: {request.url}")


def scrape_zillow_value(url: str, timeout: float = 15.0) -> ScrapeResult:
    if not is_zillow_url(url):
        raise ScrapeError(f"Not a Zillow URL: {url}")

    try:
        with httpx.Client(
            headers=_HEADERS, timeout=timeout, follow_redirects=True,
            event_hooks={"request": [_refuse_off_zillow]},
        ) as client:
            resp = client.get(url)
    except httpx.HTTPError as e:
        raise ScrapeError(f"Network error: {e}")
    if resp.status_code != 200:
        raise ScrapeError(f"Zillow returned HTTP {resp.status_code}")
    html = resp.text

    # Preferred: the __NEXT_DATA__ blob embedded for hydration. Contains a
    # well-typed `zestimate` field deep in property data.
    val = _extract_from_next_data(html)
    if val is not None and val > 0:
        return ScrapeResult(value=float(val), source="next_data")

    # Fallback: regex for "zestimate":1234567 anywhere in the page.
    val = _extract_regex(html)
    if val is not None and val > 0:
        return ScrapeResult(value=float(val), source="regex")

    raise ScrapeError(
        "Could not locate Zestimate in Zillow response — page structure may "
        "have changed, or the listing has no Zestimate."
    )


_NEXT_DATA_RE = re.compile(
    r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL
)


def _extract_from_next_data(html: str) -> Optional[float]:
    m = _NEXT_DATA_RE.search(html)
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    return _dig_for_zestimate(data)


def _dig_for_zestimate(obj) -> Optional[float]:
    """Walk the nested object looking for a 'zestimate' numeric value.

    Zillow's schema nests this under something like
      props.pageProps.componentProps.gdpClientCache[<key>].property.zestimate
    but the exact path changes; a BFS for the key is robust enough.
    """
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "zestimate" and isinstance(v, (int, float)) and v > 0:
                return float(v)
            found = _dig_for_zestimate(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _dig_for_zestimate(item)
            if found is not None:
                return found
    elif isinstance(obj, str):
        # Occasionally Zillow double-encodes — the cache value is a JSON string
        if "zestimate" in obj and len(obj) < 2_000_000:
            try:
                return _dig_for_zestimate(json.loads(obj))
            except json.JSONDecodeError:
                return None
    return None


# Matches '"zestimate":1234567' inside this property's own data block,
# not the "nearby homes" carousel. We require it to be within a small
# window of an outer property-descriptor key (hdpHomeInfo, propertyData,
# or the zpid that Zillow always stamps near the canonical property).
_REGEX_RE = re.compile(
    r'(?:"hdpHomeInfo"|"propertyData"|"zpid"\s*:\s*\d+)'
    r'[^{]{0,2000}?'  # up to ~2k chars away, non-greedy
    r'"zestimate"\s*:\s*(\d{4,})',
    re.DOTALL,
)
# Fallback when the property-descriptor anchor isn't found — strictly
# avoid picking up a neighbor's Zestimate from a comp carousel by taking
# the FIRST match in the page *only if* it appears before any
# "nearbyHomes" / "similarHomes" / "comps" marker.
_FIRST_RE = re.compile(r'"zestimate"\s*:\s*(\d{4,})')
_NEIGHBOR_MARKERS = ("nearbyHomes", "similarHomes", "nearby_homes", "comps")


def _extract_regex(html: str) -> Optional[float]:
    m = _REGEX_RE.search(html)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    # Fallback: accept first zestimate only if no neighbor-listing marker
    # appears before it in the page.
    m = _FIRST_RE.search(html)
    if not m:
        return None
    first_pos = m.start()
    for marker in _NEIGHBOR_MARKERS:
        pos = html.find(marker)
        if 0 <= pos < first_pos:
            return None  # first match is likely a neighbor; refuse
    try:
        return float(m.group(1))
    except ValueError:
        return None
