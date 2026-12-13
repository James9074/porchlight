"""Serves the built UI: one page at `/`, its hashed files under `/assets/`.

The app routes on the URL's hash, so `/` is its only page. A path that names
nothing is a 404, not the page: a browser asking for a script from before an
update must be told that it is gone.
"""
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

# The page is always checked, so an update is picked up on the next load; what
# it names is content-hashed, so it never changes.
HTML_HEADERS = {"Cache-Control": "no-cache"}
ASSET_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}
# Icons and the manifest keep their names, so they may change under them.
PLAIN_HEADERS = {"Cache-Control": "public, max-age=3600"}
MEDIA_TYPES = {".webmanifest": "application/manifest+json"}


def static_file(root: Path, full_path: str) -> Optional[Path]:
    """The file under `root` that `full_path` names, or None. Uvicorn decodes
    %2F before routing, so `/..%2Fx` arrives as `../x`: resolve and require
    the result to stay inside root. A NUL (%00) makes realpath raise
    ValueError: treat it as not found."""
    base = root.resolve()
    try:
        requested = (root / full_path).resolve()
    except (ValueError, OSError):
        return None
    if requested.is_relative_to(base) and requested.is_file():
        return requested
    return None


def mount_static(app: FastAPI, root: Path) -> None:
    """Register the route. Last, since it claims every GET."""

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_ui(full_path: str):
        found = static_file(root, full_path or "index.html")
        if not found:
            raise HTTPException(404)
        if found.suffix == ".html":
            return FileResponse(found, media_type="text/html", headers=HTML_HEADERS)
        hashed = found.is_relative_to((root / "assets").resolve())
        return FileResponse(found, media_type=MEDIA_TYPES.get(found.suffix),
                            headers=ASSET_HEADERS if hashed else PLAIN_HEADERS)
