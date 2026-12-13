"""Auth-boundary regressions: CSRF from same-site hosts, with sign-in on and off,
the post-login open redirect and the non-ASCII API key. The harness runs with
AUTH_ENABLED=false, so each test that needs it flips it on."""
import base64
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from sqlmodel import select

from backend.app import auth as auth_mod
from backend.app import main as main_mod
from backend.app.main import app
from backend.app.db.models import ManualAssetRow

OTHER = "https://notes.example"  # another host on the same site


def _session_cookie(data: dict) -> str:
    # Same encoding as Starlette's SessionMiddleware, signed with the app's secret.
    payload = base64.b64encode(json.dumps(data).encode())
    signed = TimestampSigner(str(main_mod._SESSION_SECRET)).sign(payload).decode()
    return f"porchlight_session={signed}"


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(auth_mod, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_mod, "API_KEY", "test-key-abc")
    monkeypatch.setattr(auth_mod, "REDIRECT_URI", "https://finance.example/auth/callback")
    monkeypatch.delenv("APP_ORIGIN", raising=False)
    return TestClient(app, follow_redirects=False)


SIGNED_IN = {"Cookie": _session_cookie({"user": {"username": "sam"}})}


ASSET = {"name": "Boat", "type": "other", "value": 9000, "as_of": "2026-01-01"}


def _assets(session):
    session.expire_all()
    return session.exec(select(ManualAssetRow).where(ManualAssetRow.name == "Boat")).all()


# ------------------------------------------------------------------ CSRF

@pytest.mark.parametrize("extra", [
    {"Origin": OTHER},                                   # older browser: Origin only
    {"Sec-Fetch-Site": "same-site", "Origin": OTHER},    # a page on a sibling host
    {"Sec-Fetch-Site": "cross-site"},
    {},                                                  # no provenance at all: fail closed
    {"Origin": "null"},                                  # sandboxed iframe
])
def test_cross_origin_write_is_rejected(auth_on, session, extra):
    r = auth_on.post("/api/manual-assets", json=ASSET, headers={**SIGNED_IN, **extra})
    assert r.status_code == 403, r.text
    assert _assets(session) == []


def test_cross_origin_bodiless_post_is_rejected(auth_on):
    # categorize?force=true wiped every manual category; the 403 is before the handler.
    r = auth_on.post("/api/simplefin/categorize?force=true",
                     headers={**SIGNED_IN, "Origin": OTHER, "Content-Type": "text/plain"})
    assert r.status_code == 403
    # Logout is a cookie POST too.
    r = auth_on.post("/auth/logout", headers={**SIGNED_IN, "Sec-Fetch-Site": "same-site"})
    assert r.status_code == 403


@pytest.mark.parametrize("extra", [
    {"Sec-Fetch-Site": "same-origin", "Origin": "https://finance.example"},
    {"Sec-Fetch-Site": "none"},                          # user-initiated
    {"Origin": "https://finance.example"},               # public origin, no Sec-Fetch-*
    {"Origin": "http://testserver"},                     # the request's own origin
])
def test_same_origin_post_still_works(auth_on, extra):
    r = auth_on.post("/auth/logout", headers={**SIGNED_IN, **extra})
    assert r.status_code == 302
    assert r.headers["location"] == "/auth/login"


def test_same_origin_write_and_api_key_still_work(auth_on, session):
    r = auth_on.post("/api/manual-assets", json=ASSET, headers={**SIGNED_IN, "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 201, r.text
    # A script with the API key isn't a CSRF vector: a page can't set the header.
    r = auth_on.post("/api/manual-assets", json=ASSET, headers={"X-API-Key": "test-key-abc", "Origin": OTHER})
    assert r.status_code == 201, r.text
    rows = _assets(session)
    assert len(rows) == 2
    for a in rows:
        assert auth_on.delete(f"/api/manual-assets/{a.id}",
                              headers={"X-API-Key": "test-key-abc"}).status_code == 204


@pytest.mark.parametrize("extra,ok", [
    ({}, True),                                          # curl on the same network
    ({"Sec-Fetch-Site": "same-origin"}, True),
    ({"Origin": "http://testserver"}, True),
    ({"Origin": OTHER}, False),
    ({"Sec-Fetch-Site": "cross-site"}, False),
])
def test_with_sign_in_off_other_sites_still_cannot_write(client, session, extra, ok):
    r = client.post("/api/manual-assets", json=ASSET, headers=extra)
    assert r.status_code == (201 if ok else 403)
    assert len(_assets(session)) == int(ok)
    for a in _assets(session):
        client.delete(f"/api/manual-assets/{a.id}")


def test_no_other_origin_may_read(client):
    r = client.get("/api/accounts", headers={"Origin": OTHER})
    assert "access-control-allow-origin" not in r.headers


# ------------------------------------------------------------------ open redirect

@pytest.mark.parametrize("bad", [
    "//evil.example/phish", "https://evil.example/", "/\\evil.example", "evil", "", None,
])
def test_safe_next_rejects_off_site(bad):
    assert auth_mod._safe_next(bad) == "/"


def test_safe_next_keeps_local_deep_link():
    assert auth_mod._safe_next("/cashflow?start=a&end=b") == "/cashflow?start=a&end=b"


@pytest.fixture
def oauth(monkeypatch, auth_on):
    monkeypatch.setattr(auth_mod, "OIDC_ISSUER", "https://id.example")
    monkeypatch.setattr(auth_mod, "CLIENT_ID", "cid")
    monkeypatch.setattr(auth_mod, "ALLOWED_USERS", {"sam"})
    monkeypatch.setattr(auth_mod, "_provider", lambda: {
        k: f"https://id.example/{k}" for k in ("authorization_endpoint", "token_endpoint", "userinfo_endpoint")})
    monkeypatch.setattr(auth_mod.httpx, "post", lambda url, **kw: httpx.Response(200, json={"access_token": "tok"}))
    monkeypatch.setattr(auth_mod.httpx, "get", lambda url, **kw: httpx.Response(200, json={"preferred_username": "sam"}))
    # https base so the Secure session cookie round-trips.
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def _sign_in(client, next_):
    loc = client.get("/auth/login", params={"next": next_}).headers["location"]
    state = parse_qs(urlparse(loc).query)["state"][0]
    return client.get("/auth/callback", params={"code": "c", "state": state})


@pytest.mark.parametrize("bad", ["//evil.example/phish", "https://evil.example/"])
def test_login_never_redirects_off_site(oauth, bad):
    r = _sign_in(oauth, bad)
    assert r.status_code == 302
    assert r.headers["location"] == "/"


def test_login_returns_to_full_deep_link(oauth):
    r = _sign_in(oauth, "/cashflow?start=2026-01-01&end=2026-02-01")
    assert r.headers["location"] == "/cashflow?start=2026-01-01&end=2026-02-01"


def test_callback_rechecks_next_from_an_old_cookie(oauth):
    oauth.cookies.set("porchlight_session", _session_cookie(
        {"oauth_state": "s", "oauth_next": "//evil.example/phish"}).split("=", 1)[1])
    r = oauth.get("/auth/callback", params={"code": "c", "state": "s"})
    assert r.headers["location"] == "/"


def test_auth_disabled_login_shortcut_is_safe_too():
    r = TestClient(app, follow_redirects=False).get("/auth/login", params={"next": "//evil.example"})
    assert r.headers["location"] == "/"


def test_middleware_encodes_the_deep_link(auth_on):
    r = auth_on.get("/cashflow?start=2026-01-01&end=2026-02-01")
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q == {"next": ["/cashflow?start=2026-01-01&end=2026-02-01"]}


# ------------------------------------------------------------------ non-ASCII key

@pytest.mark.parametrize("headers", [
    {"X-API-Key": b"caf\xe9"},
    {"Authorization": b"Bearer \xff\xfe"},
])
def test_non_ascii_api_key_is_401_not_500(auth_on, headers):
    assert auth_on.get("/api/accounts", headers=headers).status_code == 401
    assert auth_on.post("/api/sync", headers={**headers, "Origin": OTHER}).status_code == 403


# ------------------------------------------------------------------ host names with sign-in off (DNS rebinding)

@pytest.mark.parametrize("host, status", [
    ("localhost:8000", 200), ("127.0.0.1:8000", 200), ("[::1]:8000", 200), ("192.0.2.7:8000", 200),
    ("homeserver:8000", 200), ("homeserver.local", 200), ("money.home.arpa", 200),
    ("evil.example:8000", 421), ("localhost.evil.example", 421), ("127.0.0.1.evil.example", 421), ("[bad", 421),
])
def test_without_sign_in_only_private_names_are_answered(client, monkeypatch, host, status):
    for k in ("ALLOWED_HOSTS", "APP_ORIGIN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(auth_mod, "REDIRECT_URI", "")
    assert client.get("/api/accounts", headers={"Host": host}).status_code == status


def test_a_rebound_page_cannot_write(client, session):
    r = client.post("/api/manual-assets", json=ASSET, headers={"Host": "evil.example:8000", "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 421
    assert _assets(session) == []


def test_the_owner_can_name_a_host(client, monkeypatch):
    monkeypatch.setenv("ALLOWED_HOSTS", "money.example.com, other.example.com")
    assert client.get("/api/accounts", headers={"Host": "Money.Example.com"}).status_code == 200
    monkeypatch.setenv("ALLOWED_HOSTS", "")
    monkeypatch.setenv("APP_ORIGIN", "https://money.example.com")
    assert client.get("/api/accounts", headers={"Host": "money.example.com:443"}).status_code == 200


def test_with_sign_in_the_proxy_may_use_any_name(auth_on):
    assert auth_on.get("/api/accounts", headers={"Host": "anything.example"}).status_code == 401
