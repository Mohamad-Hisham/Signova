"""Serve the production web build alongside the Signova API."""

from contextlib import suppress
from ipaddress import ip_address
from os import environ
from pathlib import Path

from app.main import app
from fastapi import Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
INDEX = DIST / "index.html"


if "CONTAINER_APP_NAME" in environ:

    @app.middleware("http")
    async def restore_client_address(request: Request, call_next):
        # Azure ingress appends its observed client IP on the right.
        """Restore the client IP address observed by Azure ingress when it is valid and dispatch the
        request.

        :param request: HTTP request with the optional forwarded-for header.
        :param call_next: Async downstream request handler.
        :returns: Response returned by the downstream application.
        """
        forwarded = request.headers.getlist("x-forwarded-for")
        if forwarded:
            with suppress(ValueError):
                client = ip_address(forwarded[-1].rpartition(",")[2].strip())
                request.scope["client"] = (str(client), 0)
        return await call_next(request)


async def index() -> FileResponse:
    """Serve the built frontend entry point for direct visits to SPA routes.

    :returns: File response with index.html and a no-cache response header.
    """
    return FileResponse(INDEX, headers={"Cache-Control": "no-cache"})


app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="frontend-assets")
for route in ("/", "/translator/alphabet", "/translator/words", "/sign-library"):
    app.add_api_route(route, index, methods=["GET", "HEAD"], include_in_schema=False)
