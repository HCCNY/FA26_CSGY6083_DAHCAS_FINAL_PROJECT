"""Entry point for the Cruise Trip Booking API.

Start the development server from the project root with:

    uvicorn main:app --reload

The API documentation is then at http://127.0.0.1:8000/docs.
"""
import logging
import mimetypes
import re
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.api.router import api_router
from app.core.config import get_session_settings

# Serve scripts and styles with the right type on every computer. On some
# Windows machines the registry maps .js to text/plain, and with the
# X-Content-Type-Options: nosniff header below the browser then refuses to run
# the page's JavaScript (pages get stuck on "Loading...").
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

# Load the MySQL settings from .env into the environment before anything
# connects to the database.
load_dotenv()

class _HideResetToken(logging.Filter):
    """Keep password-reset tokens out of uvicorn's access log (they sit in the URL)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                re.sub(r"(token=)[^&\s]+", r"\1[hidden]", arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        return True


logging.getLogger("uvicorn.access").addFilter(_HideResetToken())

_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")
_NO_STORE_PREFIXES = ("/login", "/register", "/logout", "/auth", "/account", "/forgot-password", "/reset-password", "/api/admin", "/dashboard", "/admin", "/make_payment", "/booking_payments", "/my-bookings", "/book_trip")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )

        path = request.url.path
        if not path.startswith(_DOCS_PATHS):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self'; script-src 'self'; "
                "form-action 'self'; frame-ancestors 'none'; base-uri 'self'",
            )

        if path.startswith(_NO_STORE_PREFIXES):
            response.headers["Cache-Control"] = "no-store"
        elif response.headers.get("content-type", "").startswith("text/html"):
            # Pages are small: make browsers check for a newer copy every time,
            # so a changed page (and the ?v= script links in it) shows up at once.
            response.headers.setdefault("Cache-Control", "no-cache")

        return response


session_settings = get_session_settings()

# Create the FastAPI application and register every endpoint
# (see app/api/router.py for the list).
app = FastAPI()
app.add_middleware(
    SessionMiddleware,
    secret_key=session_settings.secret_key,
    session_cookie=session_settings.cookie_name,
    max_age=session_settings.max_age,
    same_site=session_settings.same_site,
    https_only=session_settings.https_only,
)
app.add_middleware(SecurityHeadersMiddleware)
# Compress larger responses, e.g. the 230 KB coastline file behind the route maps.
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.include_router(api_router)
app.mount(
    "/static",
    StaticFiles(directory=Path(__file__).resolve().parent / "app" / "static"),
    name="static",
)
