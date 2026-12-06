"""Authentication routes: registration, login, logout, and current-user inspection."""

import mysql.connector
from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.security import (
    get_or_create_csrf_token,
    hash_password,
    normalize_username,
    rotate_csrf_token,
    validate_registration_input,
    verify_csrf_token,
    verify_password_constant_time,
)
from app.core.templates import templates
from app.dependencies.auth import (
    SESSION_CUSTOMER_ID_KEY,
    SESSION_ROLE_KEY,
    SESSION_USER_ID_KEY,
    SESSION_USERNAME_KEY,
    get_current_user,
    landing_path,
    require_authenticated,
)
from app.repositories.user_repository import (
    AuthenticatedUser,
    DuplicateUsernameError,
    get_user_by_username,
    record_login,
    register_customer,
)

router = APIRouter()

REGISTER_FIELDS = (
    "username",
    "first_name",
    "last_name",
    "dob",
    "street",
    "city",
    "state",
    "zipcode",
    "country",
    "gender",
    "nationality",
    "email",
    "phone",
)


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)


def _check_csrf(request: Request, token: str) -> None:
    if not verify_csrf_token(request, token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )


def _register_response(
    request: Request, form_data: dict[str, str], errors: list[str], status_code: int
):
    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context={
            "current_user": None,
            "csrf_token": get_or_create_csrf_token(request),
            "errors": errors,
            "form_data": form_data,
        },
        status_code=status_code,
    )


def _login_response(
    request: Request,
    *,
    error: str | None,
    username: str,
    status_code: int,
):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "current_user": None,
            "csrf_token": get_or_create_csrf_token(request),
            "notice": None,
            "error": error,
            "username": username,
        },
        status_code=status_code,
    )


@router.get("/register", response_class=HTMLResponse, include_in_schema=False)
def register_page(
    request: Request,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    if current_user is not None:
        return _redirect(landing_path(current_user))
    return _register_response(
        request, {name: "" for name in REGISTER_FIELDS}, [], status.HTTP_200_OK
    )


@router.post("/register", response_class=HTMLResponse, include_in_schema=False)
def register_submit(
    request: Request,
    username: str = Form(default=""),
    first_name: str = Form(default=""),
    last_name: str = Form(default=""),
    dob: str = Form(default=""),
    street: str = Form(default=""),
    city: str = Form(default=""),
    state: str = Form(default=""),
    zipcode: str = Form(default=""),
    country: str = Form(default=""),
    gender: str = Form(default=""),
    nationality: str = Form(default=""),
    email: str = Form(default=""),
    phone: str = Form(default=""),
    password: str = Form(default=""),
    confirm_password: str = Form(default=""),
    csrf_token: str = Form(default=""),
):
    _check_csrf(request, csrf_token)

    # Passwords are never sent back to the page; everything else is, so the user
    # does not have to retype the form after a mistake.
    preserved_form = {
        "username": username.strip(),
        "first_name": first_name.strip(),
        "last_name": last_name.strip(),
        "dob": dob.strip(),
        "street": street.strip(),
        "city": city.strip(),
        "state": state.strip(),
        "zipcode": zipcode.strip(),
        "country": country.strip(),
        "gender": gender.strip().upper(),
        "nationality": nationality.strip(),
        "email": email.strip(),
        "phone": phone.strip(),
    }

    registration, errors = validate_registration_input(
        username=username,
        first_name=first_name,
        last_name=last_name,
        dob=dob,
        street=street,
        city=city,
        state=state,
        zipcode=zipcode,
        country=country,
        gender=gender,
        nationality=nationality,
        email=email,
        phone=phone,
        password=password,
        confirm_password=confirm_password,
    )
    if errors or registration is None:
        return _register_response(
            request, preserved_form, errors, status.HTTP_400_BAD_REQUEST
        )

    try:
        register_customer(registration, hash_password(registration.password))
    except DuplicateUsernameError:
        return _register_response(
            request,
            preserved_form,
            ["That username is already taken. Please choose another."],
            status.HTTP_409_CONFLICT,
        )
    except (mysql.connector.Error, KeyError, ValueError):
        return _register_response(
            request,
            preserved_form,
            ["Registration is temporarily unavailable. Please try again later."],
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    rotate_csrf_token(request)
    return _redirect("/login?registered=1")


@router.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(
    request: Request,
    registered: int | None = None,
    logged_out: int | None = None,
    reset: int | None = None,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    if current_user is not None:
        return _redirect(landing_path(current_user))

    notice = None
    if registered == 1:
        notice = "Account created successfully. Please log in."
    elif logged_out == 1:
        notice = "You have been logged out."
    elif reset == 1:
        notice = "Your password was changed. Please sign in with it."

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "current_user": None,
            "csrf_token": get_or_create_csrf_token(request),
            "notice": notice,
            "error": None,
            "username": "",
        },
    )


@router.post("/login", response_class=HTMLResponse, include_in_schema=False)
def login_submit(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    csrf_token: str = Form(default=""),
):
    _check_csrf(request, csrf_token)

    clean_username = normalize_username(username)
    # The same vague message is used for "no such user" and "wrong password", so an
    # attacker cannot use the login page to find out which usernames exist.
    bad_login = "Invalid username or password."

    if not clean_username or not password:
        return _login_response(
            request,
            error=bad_login,
            username=username.strip(),
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        record = get_user_by_username(clean_username)
    except (mysql.connector.Error, KeyError, ValueError):
        return _login_response(
            request,
            error="Sign in is temporarily unavailable. Please try again later.",
            username=username.strip(),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    is_valid = verify_password_constant_time(
        password,
        record.password_hash if record is not None else None,
    )
    if not is_valid or record is None:
        return _login_response(
            request,
            error=bad_login,
            username=username.strip(),
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user = record.user
    try:
        record_login(user.user_id)
    except mysql.connector.Error:
        pass  # the timestamp is nice to have; never block a valid login for it

    # Start a brand-new session on login (prevents session fixation).
    request.session.clear()
    rotate_csrf_token(request)
    request.session[SESSION_USER_ID_KEY] = user.user_id
    request.session[SESSION_ROLE_KEY] = user.role
    request.session[SESSION_USERNAME_KEY] = user.username
    request.session[SESSION_CUSTOMER_ID_KEY] = user.customer_id

    return _redirect(landing_path(user))


def _sign_out(request: Request) -> RedirectResponse:
    request.session.clear()
    rotate_csrf_token(request)
    return _redirect("/login?logged_out=1")


@router.post("/logout", include_in_schema=False)
def logout_submit(
    request: Request,
    csrf_token: str = Form(default=""),
):
    _check_csrf(request, csrf_token)
    return _sign_out(request)


@router.get("/logout", include_in_schema=False)
def logout_link(request: Request):
    """Plain link used by the static dashboard pages' "Sign Out" buttons.

    Signing out only ends the visitor's own session, so the worst a forged request
    can do is log someone out. The base template's button still uses POST + CSRF.
    """
    return _sign_out(request)


@router.get("/auth/me", tags=["auth"])
def auth_me(
    current_user: AuthenticatedUser = Depends(require_authenticated),
) -> dict[str, object]:
    """Return the signed-in user's profile without sensitive fields."""
    return {
        "user_id": current_user.user_id,
        "username": current_user.username,
        "role": current_user.role,
        "customer_id": current_user.customer_id,
        "group_id": current_user.group_id,
        "first_name": current_user.first_name,
        "last_name": current_user.last_name,
    }
