"""Sign-in with any OpenID Connect provider, plus an optional API key.

Flow:
  1. The browser hits `/auth/login` → 302 to the provider's authorize endpoint
     (found through its discovery document) with a random state and a PKCE
     challenge; both secrets are kept in the signed session cookie.
  2. The provider redirects back to `/auth/callback?code=...&state=...`.
  3. We verify the state, exchange the code for an access token, read the
     provider's userinfo, check it against `ALLOWED_USERS` and set
     `request.session["user"]`.
  4. The access token is discarded: the signed session cookie is the only
     ongoing credential.

The gate itself is a middleware in main.py: an unauthenticated API call gets
401, a page load is sent to `/auth/login`.
"""
from __future__ import annotations
import base64
import hashlib
import os
import secrets
import time
from typing import Optional
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse


AUTH_ENABLED = os.environ.get("AUTH_ENABLED", "true").lower() in ("1", "true", "yes")
OIDC_ISSUER = os.environ.get("OIDC_ISSUER", "").strip().rstrip("/")
CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "").strip()
CLIENT_SECRET = os.environ.get("OIDC_CLIENT_SECRET", "").strip()
REDIRECT_URI = os.environ.get("OIDC_REDIRECT_URI", "").strip()
SCOPES = os.environ.get("OIDC_SCOPES", "").strip() or "openid profile email"
# Who may sign in: user names, email addresses or subject ids as the provider
# reports them, comma separated. Empty lets nobody in, since many providers
# will sign in anyone who asks; `*` lets in everyone the provider does.
ALLOWED_USERS = {
    u.strip().lower() for u in os.environ.get("ALLOWED_USERS", "").split(",") if u.strip()
}
# Optional static API key for scripted/programmatic access (curl, test
# harnesses, external tools). When set, requests carrying the key via
# `X-API-Key: <key>` or `Authorization: Bearer <key>` bypass the session
# check. Empty string disables the feature entirely.
API_KEY = os.environ.get("API_KEY", "").strip()

DISCOVERY_TTL_SEC = 3600


def _tls_verify() -> bool | str:
    """TLS verification for the calls to the provider: always on. A provider
    behind a private CA needs OIDC_CA_BUNDLE, a bundle that includes its root:
    an unverified peer could take the client secret and name any user."""
    return os.environ.get("OIDC_CA_BUNDLE", "").strip() or True


TLS_VERIFY = _tls_verify()


def _safe_next(n: Optional[str]) -> str:
    """Only a same-origin path may be a post-login destination. `//host` and
    `/\\host` are protocol-relative URLs a browser takes off-site."""
    if not n or not n.startswith("/") or n.startswith("//") or n.startswith("/\\"):
        return "/"
    parts = urlsplit(n)
    return "/" if parts.scheme or parts.netloc else n


_discovered: dict = {"issuer": None, "doc": None, "expires": 0.0}


def _provider() -> dict:
    """The provider's discovery document, kept for an hour."""
    if (_discovered["doc"] is not None and _discovered["issuer"] == OIDC_ISSUER
            and time.monotonic() < _discovered["expires"]):
        return _discovered["doc"]
    try:
        r = httpx.get(f"{OIDC_ISSUER}/.well-known/openid-configuration",
                      timeout=15.0, verify=TLS_VERIFY)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Sign-in provider can't be reached: {e}")
    doc = r.json() if r.status_code == 200 else {}
    if not all(doc.get(k) for k in ("authorization_endpoint", "token_endpoint", "userinfo_endpoint")):
        raise HTTPException(502, "Sign-in provider has no usable discovery document; check OIDC_ISSUER")
    _discovered.update(issuer=OIDC_ISSUER, doc=doc, expires=time.monotonic() + DISCOVERY_TTL_SEC)
    return doc


def _challenge(verifier: str) -> str:
    """PKCE S256."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _names(claims: dict) -> list[str]:
    """What the allow-list may name this user by. An address the provider says
    it hasn't verified is not one of them."""
    out = [claims.get("preferred_username"), claims.get("sub")]
    if claims.get("email_verified") is not False:
        out.append(claims.get("email"))
    return [str(n).strip() for n in out if n]


def _allowed(claims: dict) -> bool:
    return "*" in ALLOWED_USERS or any(n.lower() in ALLOWED_USERS for n in _names(claims))


router = APIRouter(prefix="/auth")


@router.get("/login")
def login(request: Request, next: str = "/"):
    """Kick off the sign-in. `next` lets us bounce back to the page the user
    was trying to reach before we redirected them."""
    if not AUTH_ENABLED:
        return RedirectResponse(url=_safe_next(next))
    if not (OIDC_ISSUER and CLIENT_ID and REDIRECT_URI):
        raise HTTPException(
            503, "Sign-in is on but not set up. Set OIDC_ISSUER, OIDC_CLIENT_ID and "
                 "OIDC_REDIRECT_URI, or AUTH_ENABLED=false on a network you trust.")

    provider = _provider()
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    request.session["oauth_state"] = state
    request.session["oauth_verifier"] = verifier
    request.session["oauth_next"] = _safe_next(next)
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPES,
        "state": state,
        "code_challenge": _challenge(verifier),
        "code_challenge_method": "S256",
    }
    endpoint = provider["authorization_endpoint"]
    return RedirectResponse(
        url=f"{endpoint}{'&' if '?' in endpoint else '?'}{urlencode(params)}", status_code=302)


@router.get("/callback")
def callback(request: Request, code: Optional[str] = None, state: Optional[str] = None,
             error: Optional[str] = None):
    if error:
        raise HTTPException(400, f"The sign-in provider refused: {error}")
    if not code or not state:
        raise HTTPException(400, "Missing code or state")
    expected_state = request.session.pop("oauth_state", None)
    verifier = request.session.pop("oauth_verifier", None)
    if not expected_state or not secrets.compare_digest(state.encode(), expected_state.encode()):
        raise HTTPException(400, "State mismatch: the sign-in expired, try again")

    provider = _provider()
    form = {
        "client_id": CLIENT_ID,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
    }
    if verifier:
        form["code_verifier"] = verifier
    basic = None
    if CLIENT_SECRET:
        if "client_secret_post" in (provider.get("token_endpoint_auth_methods_supported") or []):
            form["client_secret"] = CLIENT_SECRET
        else:  # what the standard says a provider takes when it doesn't say
            basic = (CLIENT_ID, CLIENT_SECRET)
    try:
        token_resp = httpx.post(
            provider["token_endpoint"], data=form, auth=basic,
            headers={"Accept": "application/json"}, timeout=15.0, verify=TLS_VERIFY,
        )
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Token exchange failed: {e}")
    if token_resp.status_code != 200:
        raise HTTPException(502, f"Token exchange failed: HTTP {token_resp.status_code}")
    access_token = token_resp.json().get("access_token")
    if not access_token:
        raise HTTPException(502, "The sign-in provider returned no access token")

    try:
        user_resp = httpx.get(
            provider["userinfo_endpoint"],
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15.0, verify=TLS_VERIFY,
        )
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Reading the user failed: {e}")
    if user_resp.status_code != 200:
        raise HTTPException(502, f"Reading the user failed: HTTP {user_resp.status_code}")
    claims = user_resp.json()
    names = _names(claims)
    if not names:
        raise HTTPException(502, "The sign-in provider named no user")
    if not ALLOWED_USERS:
        raise HTTPException(403, f"Nobody is allowed in yet. Set ALLOWED_USERS, for example to {names[0]!r}")
    if not _allowed(claims):
        raise HTTPException(403, f"User {names[0]!r} is not allowed")

    request.session["user"] = {
        "username": names[0],
        "name": claims.get("name") or names[0],
        "avatar_url": claims.get("picture"),
    }
    dest = _safe_next(request.session.pop("oauth_next", None))
    return RedirectResponse(url=dest, status_code=302)


@router.post("/logout")
def logout(request: Request):
    """POST only — a GET variant would let an attacker force-logout via
    <img src=".../auth/logout"> or aggressive link prefetching.
    """
    request.session.clear()
    return RedirectResponse(url="/auth/login", status_code=302)


@router.get("/me")
def me(request: Request):
    if not AUTH_ENABLED:
        return {"username": "anonymous", "auth_enabled": False}
    user = request.session.get("user")
    if not user:
        raise HTTPException(401, "Not authenticated")
    return {**user, "auth_enabled": True}


def check_api_key(request: Request) -> bool:
    """Constant-time check of the X-API-Key header (or Authorization: Bearer)."""
    if not API_KEY:
        return False
    provided = request.headers.get("x-api-key") or ""
    if not provided:
        auth = request.headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()
    # Compare bytes: compare_digest raises TypeError on non-ASCII str, and
    # Starlette decodes header bytes as latin-1, so a stray \xe9 was a 500.
    return bool(provided) and secrets.compare_digest(provided.encode("utf-8"), API_KEY.encode("utf-8"))
