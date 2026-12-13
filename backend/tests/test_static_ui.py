"""Serving the built UI: the page, its hashed files, cache headers, and nothing outside its folder."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import auth as auth_mod
from backend.app.main import app as real_app
from backend.app.static_ui import mount_static, static_file


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "static"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("PAGE")
    (root / "favicon.svg").write_text("<svg/>")
    (root / "manifest.webmanifest").write_text("{}")
    (root / "assets" / "index-abc123.js").write_text("js")
    (root / "assets" / "face-abc123.woff2").write_bytes(b"wOF2")
    (tmp_path / "secret.txt").write_text("secret")
    app = FastAPI()
    mount_static(app, root)
    return TestClient(app, follow_redirects=False)


@pytest.mark.parametrize("path", ["/", "/?source=pwa", "/index.html"])
def test_the_page_is_never_cached_stale(site, path):
    r = site.get(path)
    assert (r.status_code, r.text) == (200, "PAGE")
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("f", ["index-abc123.js", "face-abc123.woff2"])
def test_hashed_files_are_immutable(site, f):
    r = site.get(f"/assets/{f}")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_icons_and_manifest_may_change_under_their_names(site):
    r = site.get("/favicon.svg")
    assert r.status_code == 200 and "immutable" not in r.headers["cache-control"]
    r = site.get("/manifest.webmanifest")
    assert r.headers["content-type"].startswith("application/manifest+json")


@pytest.mark.parametrize("path", [
    "/assets/index-gone.js", "/spending", "/api/nope", "/assets", "/assets/",
    "/..%2Fsecret.txt", "/assets/..%2F..%2Fsecret.txt", "/%00",
])
def test_what_is_not_there_is_404_not_the_page(site, path):
    r = site.get(path)
    assert r.status_code == 404
    assert "PAGE" not in r.text and "secret" not in r.text


def test_static_file_stays_inside_root(tmp_path):
    root = tmp_path / "static"
    (root / "sub").mkdir(parents=True)
    (root / "index.html").write_text("page")
    (tmp_path / "secret.txt").write_text("secret")
    (root / "link.txt").symlink_to(tmp_path / "secret.txt")

    assert static_file(root, "index.html") == (root / "index.html").resolve()
    # Uvicorn hands /..%2Fsecret.txt and /%2e%2e/secret.txt over as ../secret.txt.
    # %00 reaches here as a NUL; realpath raises on it, which must not be a 500.
    for p in ("../secret.txt", "sub/../../secret.txt", "link.txt", "sub", "",
              "\x00", "index.html\x00", "foo\x00bar"):
        assert static_file(root, p) is None, p


def test_sign_in_gates_the_page_and_leaves_assets_public(monkeypatch):
    monkeypatch.setattr(auth_mod, "AUTH_ENABLED", True)
    client = TestClient(real_app, follow_redirects=False)
    assert client.get("/").headers["location"] == "/auth/login?next=%2F"
    # Hashed scripts and fonts carry no data. (404: nothing is built here.)
    assert client.get("/assets/index-abc123.js").status_code == 404
