"""Auth endpoint tests.

The test harness runs with AUTH_ENABLED=false so most routes are reachable
without a session. These tests verify the auth endpoints exist and behave
correctly in the disabled state. Full OAuth-flow testing requires
mocking httpx and toggling the module-level AUTH_ENABLED constant; we
rely on manual/live verification for the enabled path.
"""


def test_auth_me_returns_anonymous_when_disabled(client):
    r = client.get("/auth/me")
    assert r.status_code == 200
    body = r.json()
    assert body["auth_enabled"] is False
    assert body["username"] == "anonymous"


def test_auth_login_bypasses_when_disabled(client):
    r = client.get("/auth/login", follow_redirects=False)
    # In disabled mode, login is a pass-through redirect to `next`
    assert r.status_code in (302, 307)


def test_api_accessible_when_auth_disabled(client):
    # /api/health is always public; /api/accounts requires auth when enabled
    r = client.get("/api/accounts")
    assert r.status_code == 200


def test_api_key_bypasses_session_auth(monkeypatch, client):
    """When AUTH_ENABLED and API_KEY are set, an X-API-Key header grants access."""
    from backend.app import auth as auth_mod
    monkeypatch.setattr(auth_mod, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_mod, "API_KEY", "test-key-abc")

    # Without the key: 401
    r = client.get("/api/accounts")
    assert r.status_code == 401

    # With the correct key via X-API-Key: 200
    r = client.get("/api/accounts", headers={"X-API-Key": "test-key-abc"})
    assert r.status_code == 200

    # With the correct key via Bearer: 200
    r = client.get("/api/accounts", headers={"Authorization": "Bearer test-key-abc"})
    assert r.status_code == 200

    # Wrong key: 401
    r = client.get("/api/accounts", headers={"X-API-Key": "wrong"})
    assert r.status_code == 401


def test_api_key_disabled_when_empty(monkeypatch, client):
    """Empty API_KEY means no header will unlock anything."""
    from backend.app import auth as auth_mod
    monkeypatch.setattr(auth_mod, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_mod, "API_KEY", "")

    r = client.get("/api/accounts", headers={"X-API-Key": ""})
    assert r.status_code == 401
    r = client.get("/api/accounts", headers={"X-API-Key": "anything"})
    assert r.status_code == 401
