"""Forgot password: ask for a reset link by email, then use it to choose a new password.

The request page always gives the same answer, whether or not the details matched an
account, so it can't be used to find out who has an account. The link is only ever sent
by email: it is never shown on screen or written to the log.
"""

import logging
import os

import mysql.connector
from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.security import (
    MAX_PASSWORD_BYTES,
    MIN_PASSWORD_LENGTH,
    get_or_create_csrf_token,
    hash_password,
    rotate_csrf_token,
    verify_csrf_token,
)
from app.core.templates import templates
from app.core.throttle import RateLimiter
from app.dependencies.auth import get_current_user
from app.repositories.password_reset_repository import (
    COOLDOWN_SECONDS,
    TOKEN_LIFETIME_MINUTES,
    create_reset_token,
    find_customer_login,
    redeem_token,
    token_is_valid,
)
from app.repositories.user_repository import AuthenticatedUser
from app.services.mailer import MailError, send_email

router = APIRouter()
logger = logging.getLogger("uvicorn.error")

DB_ERRORS = (mysql.connector.Error, KeyError, ValueError)
# One client may ask for 5 reset links per 15 minutes; more are quietly ignored.
request_limiter = RateLimiter(max_events=5, per_seconds=15 * 60)

SAME_ANSWER = (
    "If those details match an account, we've sent a password reset link to its email. "
    f"The link works once and expires in {TOKEN_LIFETIME_MINUTES} minutes."
)


def _check_csrf(request: Request, token: str) -> None:
    if not verify_csrf_token(request, token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or missing CSRF token."
        )


def _base_url() -> str:
    return os.getenv("APP_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def _mask_email(email: str) -> str:
    """m***@example.com: enough to tell addresses apart in the log without printing them."""
    name, _, domain = email.strip().partition("@")
    return f"{name[:1]}***@{domain}" if domain else "***"


def _send_reset_email(username: str, email: str) -> None:
    """Runs after the response is sent, so a match and a non-match take the same time.

    The page always gives the same answer, so this log is the only place to see what
    really happened. It never records the token or the link.
    """
    who = f"username={username.strip()!r} email={_mask_email(email)}"
    try:
        user_id = find_customer_login(username, email)
        if user_id is None:
            logger.info("Password reset: no customer login matches %s, nothing sent", who)
            return
        token = create_reset_token(user_id)
        if token is None:
            logger.info(
                "Password reset: a link for %s was already made in the last %s seconds, "
                "nothing sent", who, COOLDOWN_SECONDS,
            )
            return
        link = f"{_base_url()}/reset-password?token={token}"
        send_email(
            email.strip(),
            "Reset your ADH Cruises password",
            "Someone asked to reset the password for your ADH Cruises account.\n\n"
            f"Choose a new password here (the link works once and expires in "
            f"{TOKEN_LIFETIME_MINUTES} minutes):\n{link}\n\n"
            "If this wasn't you, ignore this email: your password hasn't changed.\n",
        )
        logger.info("Password reset: email sent to %s", _mask_email(email))
    except MailError as exc:
        logger.error("Password reset: email for %s was NOT sent: %s", who, exc)
    except DB_ERRORS:
        logger.exception("Password reset: request for %s failed due to a database error", who)


def _forgot_page(request: Request, *, sent=False, error=None, username="", status_code=200):
    return templates.TemplateResponse(
        request=request,
        name="forgot_password.html",
        context={
            "current_user": None,
            "csrf_token": get_or_create_csrf_token(request),
            "sent_message": SAME_ANSWER if sent else None,
            "error": error,
            "username": username,
        },
        status_code=status_code,
    )


def _reset_page(request: Request, token: str, *, errors=None, invalid=False, status_code=200):
    response = templates.TemplateResponse(
        request=request,
        name="reset_password.html",
        context={
            "current_user": None,
            "csrf_token": get_or_create_csrf_token(request),
            "token": token,
            "errors": errors or [],
            "invalid": invalid,
            "min_password": MIN_PASSWORD_LENGTH,
            "max_password": MAX_PASSWORD_BYTES,
        },
        status_code=status_code,
    )
    # The address bar holds the token: don't pass it on to other sites.
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/forgot-password", response_class=HTMLResponse, include_in_schema=False)
def forgot_page(
    request: Request,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    if current_user is not None:
        return RedirectResponse(url="/account", status_code=status.HTTP_303_SEE_OTHER)
    return _forgot_page(request)


@router.post("/forgot-password", response_class=HTMLResponse, include_in_schema=False)
def forgot_submit(
    request: Request,
    background_tasks: BackgroundTasks,
    username: str = Form(default=""),
    email: str = Form(default=""),
    csrf_token: str = Form(default=""),
):
    _check_csrf(request, csrf_token)
    if not username.strip() or not email.strip():
        return _forgot_page(
            request,
            error="Enter your username and the email address on your account.",
            username=username.strip(),
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    client = request.client.host if request.client else "unknown"
    # Over the limit looks exactly like a normal request: it is just not processed.
    if request_limiter.allow(client):
        logger.info("Password reset requested for username=%r", username.strip())
        background_tasks.add_task(_send_reset_email, username, email)
    else:
        logger.warning("Password reset: client %s is over the request limit, ignored", client)
    return _forgot_page(request, sent=True)


@router.get("/reset-password", response_class=HTMLResponse, include_in_schema=False)
def reset_page(request: Request, token: str = ""):
    try:
        valid = token_is_valid(token)
    except DB_ERRORS:
        return _reset_page(request, token, invalid=True, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    if not valid:
        return _reset_page(request, "", invalid=True, status_code=status.HTTP_400_BAD_REQUEST)
    return _reset_page(request, token)


@router.post("/reset-password", response_class=HTMLResponse, include_in_schema=False)
def reset_submit(
    request: Request,
    token: str = Form(default=""),
    new_password: str = Form(default=""),
    confirm_password: str = Form(default=""),
    csrf_token: str = Form(default=""),
):
    _check_csrf(request, csrf_token)

    errors: list[str] = []
    if len(new_password) < MIN_PASSWORD_LENGTH:
        errors.append(f"The new password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    elif len(new_password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        errors.append(f"The new password must not exceed {MAX_PASSWORD_BYTES} bytes in length.")
    if new_password != confirm_password:
        errors.append("The new password and its confirmation do not match.")
    if errors:
        return _reset_page(request, token, errors=errors, status_code=status.HTTP_400_BAD_REQUEST)

    try:
        done = redeem_token(token, hash_password(new_password))
    except DB_ERRORS:
        return _reset_page(
            request, token,
            errors=["Your password could not be changed right now. Please try again."],
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if not done:
        return _reset_page(request, "", invalid=True, status_code=status.HTTP_400_BAD_REQUEST)

    rotate_csrf_token(request)
    return RedirectResponse(url="/login?reset=1", status_code=status.HTTP_303_SEE_OTHER)
