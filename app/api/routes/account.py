"""The signed-in user's own account page: see and edit your details, change your password."""

import mysql.connector
from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.security import (
    MAX_PASSWORD_BYTES,
    MIN_PASSWORD_LENGTH,
    get_or_create_csrf_token,
    hash_password,
    rotate_csrf_token,
    verify_csrf_token,
    verify_password,
)
from app.core.templates import templates
from app.dependencies.auth import get_current_user
from app.repositories.admin_customer_repository import (
    CustomerInvalidError,
    CustomerNotFoundError,
    update_customer,
)
from app.repositories.user_repository import (
    PROFILE_FIELDS,
    AuthenticatedUser,
    get_customer_profile,
    get_password_hash,
    set_password_hash,
)

router = APIRouter()

DB_ERRORS = (mysql.connector.Error, KeyError, ValueError)
SAVED_MESSAGES = {
    "profile": "Your details were saved.",
    "password": "Your password was changed.",
}


def _login_redirect() -> RedirectResponse:
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)


def _check_csrf(request: Request, token: str) -> None:
    if not verify_csrf_token(request, token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or missing CSRF token."
        )


def _page(
    request: Request,
    user: AuthenticatedUser,
    *,
    form_data: dict | None = None,
    profile_errors: list[str] | None = None,
    password_errors: list[str] | None = None,
    saved: str | None = None,
    status_code: int = 200,
):
    """Render the account page. Customers get their details form; admins only a password form."""
    if form_data is None and user.customer_id is not None:
        form_data = get_customer_profile(user.customer_id) or {}
    return templates.TemplateResponse(
        request=request,
        name="account.html",
        context={
            "current_user": user,
            "csrf_token": get_or_create_csrf_token(request),
            "form_data": form_data or {},
            "profile_errors": profile_errors or [],
            "password_errors": password_errors or [],
            "saved": SAVED_MESSAGES.get(saved or ""),
            "min_password": MIN_PASSWORD_LENGTH,
            "max_password": MAX_PASSWORD_BYTES,
        },
        status_code=status_code,
    )


@router.get("/account", response_class=HTMLResponse, include_in_schema=False)
def account_page(
    request: Request,
    saved: str | None = None,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    if current_user is None:
        return _login_redirect()
    try:
        return _page(request, current_user, saved=saved)
    except DB_ERRORS:
        return _page(
            request, current_user, form_data={},
            profile_errors=["Your details could not be loaded. Is MySQL running?"],
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


@router.post("/account/profile", response_class=HTMLResponse, include_in_schema=False)
def save_profile(
    request: Request,
    first_name: str = Form(default=""),
    last_name: str = Form(default=""),
    dob: str = Form(default=""),
    gender: str = Form(default=""),
    street: str = Form(default=""),
    city: str = Form(default=""),
    state: str = Form(default=""),
    zipcode: str = Form(default=""),
    country: str = Form(default=""),
    nationality: str = Form(default=""),
    email: str = Form(default=""),
    phone: str = Form(default=""),
    csrf_token: str = Form(default=""),
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    """Save the customer's own details. The same checks as registration apply."""
    if current_user is None:
        return _login_redirect()
    _check_csrf(request, csrf_token)
    if current_user.customer_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="This account has no customer details."
        )

    values = {
        "first_name": first_name, "last_name": last_name, "dob": dob, "gender": gender,
        "street": street, "city": city, "state": state, "zipcode": zipcode,
        "country": country, "nationality": nationality, "email": email, "phone": phone,
    }
    try:
        update_customer(current_user.customer_id, values)
    except CustomerInvalidError as exc:
        return _page(
            request, current_user, form_data=values, profile_errors=exc.errors,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    except CustomerNotFoundError:
        return _login_redirect()
    except DB_ERRORS:
        return _page(
            request, current_user, form_data=values,
            profile_errors=["Your details could not be saved right now. Please try again."],
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return RedirectResponse(url="/account?saved=profile", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/account/password", response_class=HTMLResponse, include_in_schema=False)
def change_password(
    request: Request,
    current_password: str = Form(default=""),
    new_password: str = Form(default=""),
    confirm_password: str = Form(default=""),
    csrf_token: str = Form(default=""),
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    """Change your password. You must give the current one first."""
    if current_user is None:
        return _login_redirect()
    _check_csrf(request, csrf_token)

    def refuse(errors: list[str], status_code: int = status.HTTP_400_BAD_REQUEST):
        return _page(request, current_user, password_errors=errors, status_code=status_code)

    try:
        stored_hash = get_password_hash(current_user.user_id)
        if stored_hash is None or not verify_password(current_password, stored_hash):
            return refuse(["Your current password is not correct."])

        errors: list[str] = []
        if len(new_password) < MIN_PASSWORD_LENGTH:
            errors.append(f"The new password must be at least {MIN_PASSWORD_LENGTH} characters long.")
        elif len(new_password.encode("utf-8")) > MAX_PASSWORD_BYTES:
            errors.append(f"The new password must not exceed {MAX_PASSWORD_BYTES} bytes in length.")
        elif new_password == current_password:
            errors.append("The new password must be different from your current one.")
        if new_password != confirm_password:
            errors.append("The new password and its confirmation do not match.")
        if errors:
            return refuse(errors)

        set_password_hash(current_user.user_id, hash_password(new_password))
    except DB_ERRORS:
        return refuse(
            ["Your password could not be changed right now. Please try again."],
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    rotate_csrf_token(request)
    return RedirectResponse(url="/account?saved=password", status_code=status.HTTP_303_SEE_OTHER)
