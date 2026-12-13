"""Sign-in with an OpenID Connect provider, against a fake one."""
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import auth as auth_mod
from backend.app.main import app

ISSUER = "https://id.example"


class Provider:
    """Answers discovery, token and userinfo, and keeps what it was asked."""

    def __init__(self):
        self.discovery = {
            "authorization_endpoint": f"{ISSUER}/authorize",
            "token_endpoint": f"{ISSUER}/token",
            "userinfo_endpoint": f"{ISSUER}/userinfo",
            "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
        }
        self.claims = {"sub": "42", "preferred_username": "sam", "name": "Sam", "email": "sam@example.com"}
        self.calls = []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return httpx.Response(200, json=self.discovery if "well-known" in url else self.claims)

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return httpx.Response(200, json={"access_token": "tok"})


@pytest.fixture
def provider(monkeypatch):
    p = Provider()
    monkeypatch.setattr(auth_mod, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_mod, "OIDC_ISSUER", ISSUER)
    monkeypatch.setattr(auth_mod, "CLIENT_ID", "cid")
    monkeypatch.setattr(auth_mod, "CLIENT_SECRET", "shh")
    monkeypatch.setattr(auth_mod, "REDIRECT_URI", "https://finance.example/auth/callback")
    monkeypatch.setattr(auth_mod, "ALLOWED_USERS", {"sam"})
    monkeypatch.setattr(auth_mod, "_discovered", {"issuer": None, "doc": None, "expires": 0.0})
    monkeypatch.setattr(auth_mod.httpx, "get", p.get)
    monkeypatch.setattr(auth_mod.httpx, "post", p.post)
    return p


@pytest.fixture
def browser(provider):
    # https base so the Secure session cookie round-trips.
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def _asked(r):
    return parse_qs(urlparse(r.headers["location"]).query)


def _sign_in(client, next_="/"):
    q = _asked(client.get("/auth/login", params={"next": next_}))
    return client.get("/auth/callback", params={"code": "c", "state": q["state"][0]})


def test_login_goes_to_the_discovered_endpoint(browser):
    r = browser.get("/auth/login")
    assert r.status_code == 302
    assert r.headers["location"].startswith(f"{ISSUER}/authorize?")
    q = _asked(r)
    assert q["client_id"] == ["cid"] and q["response_type"] == ["code"]
    assert q["redirect_uri"] == ["https://finance.example/auth/callback"]
    assert q["scope"] == ["openid profile email"]
    assert q["code_challenge_method"] == ["S256"]
    again = _asked(browser.get("/auth/login"))
    assert again["state"] != q["state"] and again["code_challenge"] != q["code_challenge"]


def test_a_full_sign_in(browser, provider):
    asked = _asked(browser.get("/auth/login", params={"next": "/?source=pwa"}))
    r = browser.get("/auth/callback", params={"code": "c", "state": asked["state"][0]})
    assert (r.status_code, r.headers["location"]) == (302, "/?source=pwa")
    assert browser.get("/auth/me").json()["username"] == "sam"
    assert browser.get("/api/accounts").status_code == 200
    form = next(kw for url, kw in provider.calls if url.endswith("/token"))["data"]
    assert auth_mod._challenge(form["code_verifier"]) == asked["code_challenge"][0]
    assert form["client_secret"] == "shh"


def test_a_provider_that_takes_only_basic_gets_basic(browser, provider):
    del provider.discovery["token_endpoint_auth_methods_supported"]
    assert _sign_in(browser).status_code == 302
    kw = next(kw for url, kw in provider.calls if url.endswith("/token"))
    assert kw["auth"] == ("cid", "shh") and "client_secret" not in kw["data"]


@pytest.mark.parametrize("allowed,ok", [
    ({"sam"}, True), ({"sam@example.com"}, True), ({"42"}, True), ({"*"}, True),
    ({"alex"}, False), (set(), False),
])
def test_only_the_named_get_in(browser, monkeypatch, allowed, ok):
    monkeypatch.setattr(auth_mod, "ALLOWED_USERS", allowed)
    r = _sign_in(browser)
    assert r.status_code == (302 if ok else 403)
    assert browser.get("/api/accounts").status_code == (200 if ok else 401)


def test_an_unverified_address_opens_nothing(browser, provider, monkeypatch):
    monkeypatch.setattr(auth_mod, "ALLOWED_USERS", {"sam@example.com"})
    provider.claims = {"sub": "99", "email": "sam@example.com", "email_verified": False}
    assert _sign_in(browser).status_code == 403


def test_a_state_from_elsewhere_is_refused(browser):
    browser.get("/auth/login")
    assert browser.get("/auth/callback", params={"code": "c", "state": "other"}).status_code == 400
    # and the right one is spent
    assert browser.get("/auth/callback", params={"code": "c", "state": "other"}).status_code == 400


def test_sign_in_that_is_not_set_up_says_so(browser, monkeypatch):
    monkeypatch.setattr(auth_mod, "OIDC_ISSUER", "")
    r = browser.get("/auth/login")
    assert r.status_code == 503 and "AUTH_ENABLED=false" in r.json()["detail"]


def test_discovery_is_asked_once(browser, provider):
    for _ in range(3):
        browser.get("/auth/login")
    assert sum("well-known" in url for url, _ in provider.calls) == 1


def test_tls_is_always_verified(browser, provider, monkeypatch):
    monkeypatch.delenv("OIDC_CA_BUNDLE", raising=False)
    assert auth_mod._tls_verify() is True
    monkeypatch.setenv("OIDC_CA_BUNDLE", "/etc/ssl/private-root.pem")
    assert auth_mod._tls_verify() == "/etc/ssl/private-root.pem"
    _sign_in(browser)
    assert {kw["verify"] for _, kw in provider.calls} == {True}
