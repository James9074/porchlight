"""Zillow scraper tests — all offline, no live HTTP."""
import pytest

from backend.app.engine.zillow import (
    is_zillow_url, _extract_from_next_data, _extract_regex, _dig_for_zestimate,
)


def test_is_zillow_url():
    assert is_zillow_url("https://www.zillow.com/homedetails/123-Fake-St/")
    assert is_zillow_url("https://zillow.com/abc")
    assert not is_zillow_url("https://example.com/")
    assert not is_zillow_url("not a url")
    # Lookalike hosts and plain http would pass a bare endswith("zillow.com").
    assert not is_zillow_url("https://notzillow.com/x")
    assert not is_zillow_url("https://zillow.com.evil.net/x")
    assert not is_zillow_url("http://www.zillow.com/x")


def test_scrape_refuses_redirect_off_zillow(monkeypatch):
    """The host check runs on every hop, so a redirect can't send the server's GET elsewhere."""
    import httpx
    from backend.app.engine import zillow

    requested = []

    def handler(req):
        requested.append(req.url.host)
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})

    real_client = httpx.Client
    monkeypatch.setattr(zillow.httpx, "Client",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    with pytest.raises(zillow.ScrapeError, match="non-Zillow"):
        zillow.scrape_zillow_value("https://www.zillow.com/homedetails/x/")
    assert requested == ["www.zillow.com"]


def test_dig_for_zestimate_in_nested_dict():
    blob = {
        "props": {
            "pageProps": {
                "componentProps": {
                    "gdpClientCache": {
                        "key1": {"property": {"zestimate": 1234567, "other": 1}}
                    }
                }
            }
        }
    }
    assert _dig_for_zestimate(blob) == 1234567.0


def test_dig_for_zestimate_handles_string_encoded_json():
    """Zillow sometimes stores the cache as a JSON string inside the outer blob."""
    import json
    inner = json.dumps({"property": {"zestimate": 987654}})
    blob = {"props": {"pageProps": {"componentProps": {"gdpClientCache": inner}}}}
    assert _dig_for_zestimate(blob) == 987654.0


def test_dig_for_zestimate_ignores_zero_and_non_numeric():
    blob = {"property": {"zestimate": 0}}
    assert _dig_for_zestimate(blob) is None
    blob = {"property": {"zestimate": "not a number"}}
    assert _dig_for_zestimate(blob) is None


def test_extract_from_next_data_round_trip():
    html = (
        '<html><head></head><body>'
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props": {"pageProps": {"property": {"zestimate": 750000}}}}'
        '</script></body></html>'
    )
    assert _extract_from_next_data(html) == 750000.0


def test_extract_from_next_data_missing_script_returns_none():
    assert _extract_from_next_data("<html></html>") is None


def test_extract_regex_fallback():
    html = 'blah blah "zestimate":550000 more stuff'
    assert _extract_regex(html) == 550000.0


def test_extract_regex_prefers_first_match():
    html = '"zestimate":100000 and later "zestimate":200000'
    # First match wins — the property's own zestimate comes before any comps.
    assert _extract_regex(html) == 100000.0


def test_extract_regex_no_match():
    assert _extract_regex("no zestimate here") is None
