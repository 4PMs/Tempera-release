"""Serving the built frontend with the cache rules a release needs.

`index.html` names the hashed bundle of its release. Without a Cache-Control header a browser may keep an old `index.html` for a while (it
works the lifetime out from Last-Modified), so a user kept seeing the previous release after a deploy. `index.html` and the other plain files
are therefore fetched again on every load (they are tiny), while the hashed files under /assets never change and are cached for good.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

REVALIDATE = "no-cache"  # the browser may keep a copy but must ask before using it
IMMUTABLE = "public, max-age=31536000, immutable"


class HashedAssets(StaticFiles):
    """The files under /assets carry a content hash in their name: a changed file is a new file."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = IMMUTABLE
        return response


def mount_frontend(app: FastAPI, dist: Path, homepage=None) -> None:
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", HashedAssets(directory=assets), name="assets")

    @app.get("/{frontend_path:path}", include_in_schema=False)
    def frontend(frontend_path: str):
        if frontend_path == "api" or frontend_path.startswith("api/"):
            raise HTTPException(404, "API route not found")
        root = dist.resolve()
        candidate = (root / frontend_path).resolve()
        if frontend_path and candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate, headers={"Cache-Control": REVALIDATE})
        return homepage() if homepage else FileResponse(dist / "index.html", headers={"Cache-Control": REVALIDATE})
