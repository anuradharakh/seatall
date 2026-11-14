"""Serve the web app's built files from the API (production: one address, so the sign-in cookie never crosses sites).

The folder is `apps/api/web` (the Docker image puts the Expo web export there) or SEATALL_WEB_DIR. With no folder, or
no index.html in it, nothing is added and the API behaves exactly as before, as in local development and the tests.
Call `mount_web(app)` after every API route is registered: the routes added here match any other GET.
"""

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

DEFAULT_DIR = Path(__file__).resolve().parents[1] / "web"
LONG = "public, max-age=31536000, immutable"       # built files carry a hash in their name
NEVER = "no-cache"                                  # the page itself, so a new deploy shows at once


def web_dir() -> Path | None:
    folder = Path(os.getenv("SEATALL_WEB_DIR") or DEFAULT_DIR)
    return folder.resolve() if (folder / "index.html").is_file() else None


def mount_web(app: FastAPI) -> bool:
    """Add the web app to `app`. Returns False (and adds nothing) when there is no build to serve."""
    root = web_dir()
    if root is None:
        return False

    def reply(path: Path, cache: str) -> FileResponse:
        return FileResponse(path, headers={"Cache-Control": cache})

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def web(path: str, request: Request):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")                  # a wrong API address is an API error, never the web page
        file = (root / path).resolve()
        if file.is_file() and file.is_relative_to(root):
            return reply(file, LONG if path.startswith(("_expo/", "assets/")) else NEVER)
        # A screen of the app (a reload or a shared link): the app's router takes over. Only for a browser asking for a page,
        # so a missing file or a wrong API call still gets a plain 404.
        if "." not in path.rsplit("/", 1)[-1] and "text/html" in request.headers.get("accept", ""):
            return reply(root / "index.html", NEVER)
        raise HTTPException(404, "Not Found")

    return True
