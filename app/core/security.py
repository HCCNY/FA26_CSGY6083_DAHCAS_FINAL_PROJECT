"""Password hashing, input validation, and CSRF protection utilities."""

import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import date

import bcrypt
from fastapi import Request

BCRYPT_ROUNDS = 12
MAX_PASSWORD_BYTES = 72
MIN_PASSWORD_LENGTH = 8
CSRF_SESSION_KEY = "csrf_token"

EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)
# These patterns match the CHECK constraints in sql/schema.sql, so bad input is
# rejected with a friendly message before it ever reaches MySQL.
USERNAME_REGEX = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
PHONE_REGEX = re.compile(r"^[+]?[0-9][0-9 ().-]{6,19}$")
STATE_REGEX = re.compile(r"^[A-Z]{2}$")
ZIP_REGEX = re.compile(r"^[0-9]{5}$")
ALLOWED_GENDERS = ("M", "F", "X")
MINIMUM_AGE_YEARS = 18  # the seed data gives logins to adults only

# Precomputed bcrypt hash used when a username is not found to reduce timing leakage.
DUMMY_PASSWORD_HASH = bcrypt.hashpw(
    b"dummy-timing-mitigation-password",
    bcrypt.gensalt(rounds=BCRYPT_ROUNDS),
).decode("utf-8")


@dataclass(frozen=True)
class RegistrationData:
    """Cleaned registration form values (one ADH_CUSTOMER row plus one login)."""

    username: str
    first_name: str
    last_name: str
    dob: date
    street: str
    city: str
    state: str | None
    zipcode: str | None
    country: str
    gender: str | None
    nationality: str
    email: str
    phone: str
    password: str


def normalize_email(email: str) -> str:
    return email.strip().lower()


def normalize_username(username: str) -> str:
    """Usernames are case-insensitive: store and compare them in lowercase."""
    return username.strip().lower()


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with a fresh per-password salt."""
    password_bytes = password.encode("utf-8")
    if len(password_bytes) == 0:
        raise ValueError("Password cannot be empty.")
    if len(password_bytes) > MAX_PASSWORD_BYTES:
        raise ValueError(
            f"Password must not exceed {MAX_PASSWORD_BYTES} UTF-8 bytes."
        )
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode(
        "utf-8"
    )


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password or not password_hash:
        return False
    password_bytes = password.encode("utf-8")
    if len(password_bytes) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(password_bytes, password_hash.encode("utf-8"))
    except ValueError:
        return False


def verify_password_constant_time(password: str, password_hash: str | None) -> bool:
    """Verify password while performing a dummy hash check if no user record exists."""
    if password_hash is None:
        verify_password(password, DUMMY_PASSWORD_HASH)
        return False
    return verify_password(password, password_hash)


def _years_between(born: date, today: date) -> int:
    years = today.year - born.year
    if (today.month, today.day) < (born.month, born.day):
        years -= 1
    return years


def validate_registration_input(
    *,
    username: str,
    first_name: str,
    last_name: str,
    dob: str,
    street: str,
    city: str,
    state: str,
    zipcode: str,
    country: str,
    gender: str,
    nationality: str,
    email: str,
    phone: str,
    password: str,
    confirm_password: str,
    today: date | None = None,
) -> tuple[RegistrationData | None, list[str]]:
    """Validate and clean the registration form. Returns (data, errors)."""
    errors: list[str] = []
    today = today or date.today()

    clean_username = normalize_username(username)
    clean_first = first_name.strip()
    clean_last = last_name.strip()
    clean_street = street.strip()
    clean_city = city.strip()
    clean_state = state.strip().upper()
    clean_zip = zipcode.strip()
    clean_country = country.strip()
    clean_gender = gender.strip().upper()
    clean_nationality = nationality.strip()
    clean_email = normalize_email(email)
    clean_phone = phone.strip()

    if not USERNAME_REGEX.match(clean_username):
        errors.append(
            "Username must be 3 to 30 characters: letters, numbers, dot, dash or underscore."
        )

    for label, value, limit in (
        ("First name", clean_first, 30),
        ("Last name", clean_last, 30),
        ("City", clean_city, 30),
        ("Country", clean_country, 30),
        ("Nationality", clean_nationality, 30),
        ("Street address", clean_street, 100),
    ):
        if not value:
            errors.append(f"{label} is required.")
        elif len(value) > limit:
            errors.append(f"{label} must be {limit} characters or fewer.")

    born: date | None = None
    try:
        born = date.fromisoformat(dob.strip())
    except ValueError:
        errors.append("Please enter your date of birth.")
    if born is not None:
        if born < date(1900, 1, 1) or born > today:
            errors.append("Please enter a valid date of birth.")
        elif _years_between(born, today) < MINIMUM_AGE_YEARS:
            errors.append(f"You must be at least {MINIMUM_AGE_YEARS} years old to create an account.")

    if clean_state and not STATE_REGEX.match(clean_state):
        errors.append("State must be a 2-letter code such as NY.")
    if clean_zip and not ZIP_REGEX.match(clean_zip):
        errors.append("Zip code must be 5 digits.")
    if clean_gender and clean_gender not in ALLOWED_GENDERS:
        errors.append("Gender must be M, F or X.")

    if not clean_email:
        errors.append("Email address is required.")
    elif len(clean_email) > 50 or not EMAIL_REGEX.match(clean_email):
        errors.append("Please enter a valid email address (50 characters or fewer).")

    if not clean_phone:
        errors.append("Phone number is required.")
    elif len(clean_phone) > 20 or not PHONE_REGEX.match(clean_phone):
        errors.append("Please enter a valid phone number (7 to 20 characters).")

    if not password:
        errors.append("Password is required.")
    elif len(password) < MIN_PASSWORD_LENGTH:
        errors.append(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )
    elif len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        errors.append(
            f"Password must not exceed {MAX_PASSWORD_BYTES} bytes in length."
        )

    if not confirm_password:
        errors.append("Please confirm your password.")
    elif password != confirm_password:
        errors.append("Passwords do not match.")

    if errors or born is None:
        return None, errors

    return (
        RegistrationData(
            username=clean_username,
            first_name=clean_first,
            last_name=clean_last,
            dob=born,
            street=clean_street,
            city=clean_city,
            state=clean_state or None,
            zipcode=clean_zip or None,
            country=clean_country,
            gender=clean_gender or None,
            nationality=clean_nationality,
            email=clean_email,
            phone=clean_phone,
            password=password,
        ),
        [],
    )


def validate_customer_profile(
    *,
    first_name: str,
    last_name: str,
    dob: str,
    street: str,
    city: str,
    state: str,
    zipcode: str,
    country: str,
    gender: str,
    nationality: str,
    email: str,
    phone: str,
    needs_adult: bool,
    today: date | None = None,
) -> tuple[dict | None, list[str]]:
    """Validate and clean a customer's details when an admin edits them.

    The same rules as registration, without the login and password parts.
    needs_adult is True for a customer who has a login: logins are for adults only.
    Returns (clean values keyed by column name, errors).
    """
    errors: list[str] = []
    today = today or date.today()

    clean = {
        "first_name": first_name.strip(),
        "last_name": last_name.strip(),
        "street": street.strip(),
        "city": city.strip(),
        "state": state.strip().upper(),
        "zipcode": zipcode.strip(),
        "country": country.strip(),
        "gender": gender.strip().upper(),
        "nationality": nationality.strip(),
        "email": normalize_email(email),
        "phone": phone.strip(),
    }

    for label, key, limit in (
        ("First name", "first_name", 30),
        ("Last name", "last_name", 30),
        ("City", "city", 30),
        ("Country", "country", 30),
        ("Nationality", "nationality", 30),
        ("Street address", "street", 100),
    ):
        if not clean[key]:
            errors.append(f"{label} is required.")
        elif len(clean[key]) > limit:
            errors.append(f"{label} must be {limit} characters or fewer.")

    born: date | None = None
    try:
        born = date.fromisoformat(dob.strip())
    except ValueError:
        errors.append("Please enter the date of birth.")
    if born is not None:
        if born < date(1900, 1, 1) or born > today:
            errors.append("Please enter a valid date of birth.")
        elif needs_adult and _years_between(born, today) < MINIMUM_AGE_YEARS:
            errors.append(
                f"This customer has a login, so they must be {MINIMUM_AGE_YEARS} or older."
            )

    if clean["state"] and not STATE_REGEX.match(clean["state"]):
        errors.append("State must be a 2-letter code such as NY.")
    if clean["zipcode"] and not ZIP_REGEX.match(clean["zipcode"]):
        errors.append("Zip code must be 5 digits.")
    if clean["gender"] and clean["gender"] not in ALLOWED_GENDERS:
        errors.append("Gender must be M, F or X.")

    if not clean["email"]:
        errors.append("Email address is required.")
    elif len(clean["email"]) > 50 or not EMAIL_REGEX.match(clean["email"]):
        errors.append("Please enter a valid email address (50 characters or fewer).")

    if not clean["phone"]:
        errors.append("Phone number is required.")
    elif len(clean["phone"]) > 20 or not PHONE_REGEX.match(clean["phone"]):
        errors.append("Please enter a valid phone number (7 to 20 characters).")

    if errors or born is None:
        return None, errors

    clean["dob"] = born
    clean["state"] = clean["state"] or None
    clean["zipcode"] = clean["zipcode"] or None
    clean["gender"] = clean["gender"] or None
    return clean, []


def get_or_create_csrf_token(request: Request) -> str:
    """Return the session CSRF token, creating one if absent."""
    token = request.session.get(CSRF_SESSION_KEY)
    if not isinstance(token, str) or len(token) < 32:
        token = secrets.token_urlsafe(32)
        request.session[CSRF_SESSION_KEY] = token
    return token


def rotate_csrf_token(request: Request) -> str:
    """Generate and store a fresh CSRF token in the current session."""
    token = secrets.token_urlsafe(32)
    request.session[CSRF_SESSION_KEY] = token
    return token


def verify_csrf_token(request: Request, submitted_token: str | None) -> bool:
    """Validate a submitted CSRF token against the session token in constant time."""
    expected_token = request.session.get(CSRF_SESSION_KEY)
    if (
        not isinstance(expected_token, str)
        or not isinstance(submitted_token, str)
        or not expected_token
        or not submitted_token
    ):
        return False
    return hmac.compare_digest(expected_token, submitted_token)
