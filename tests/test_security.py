"""Unit tests for password hashing, input validation, and session configuration."""

from datetime import date

import pytest

from app.core.config import get_session_settings
from app.core.security import (
    hash_password,
    validate_registration_input,
    verify_password,
    verify_password_constant_time,
)


def test_bcrypt_hash_and_verify_roundtrip():
    plaintext = "CruisePass!2026"
    hashed_one = hash_password(plaintext)
    hashed_two = hash_password(plaintext)

    assert hashed_one != plaintext
    assert hashed_one.startswith("$2b$")
    # Distinct salts must produce distinct hashes for the same password.
    assert hashed_one != hashed_two
    assert verify_password(plaintext, hashed_one) is True
    assert verify_password(plaintext, hashed_two) is True
    assert verify_password("WrongPassword!2026", hashed_one) is False


def test_bcrypt_rejects_empty_and_overlong_passwords():
    with pytest.raises(ValueError, match="empty"):
        hash_password("")

    overlong = "a" * 73
    with pytest.raises(ValueError, match="72"):
        hash_password(overlong)

    valid_hash = hash_password("ValidPass123!")
    assert verify_password(overlong, valid_hash) is False
    assert verify_password("ValidPass123!", "not-a-valid-bcrypt-hash") is False


def test_constant_time_verify_returns_false_for_missing_user():
    assert verify_password_constant_time("AnyPassword123!", None) is False


def _form(**overrides):
    form = dict(
        username=" Ada.Lovelace ",
        first_name="  Ada ",
        last_name=" Lovelace ",
        dob="1990-12-10",
        street=" 370 Jay St ",
        city=" Brooklyn ",
        state=" ny ",
        zipcode=" 11201 ",
        country=" USA ",
        gender=" f ",
        nationality=" British ",
        email=" Ada.Lovelace@Example.COM ",
        phone=" +1 (212) 555-0199 ",
        password="StrongPassword!1",
        confirm_password="StrongPassword!1",
        today=date(2026, 11, 28),
    )
    form.update(overrides)
    return form


def test_validate_registration_input_accepts_and_cleans_valid_payload():
    data, errors = validate_registration_input(**_form())

    assert errors == []
    assert data is not None
    assert data.username == "ada.lovelace"
    assert data.first_name == "Ada"
    assert data.last_name == "Lovelace"
    assert data.dob == date(1990, 12, 10)
    assert data.state == "NY"
    assert data.zipcode == "11201"
    assert data.gender == "F"
    assert data.email == "ada.lovelace@example.com"
    assert data.phone == "+1 (212) 555-0199"


def test_optional_fields_become_none_when_blank():
    data, errors = validate_registration_input(**_form(state="", zipcode="", gender=""))

    assert errors == []
    assert data.state is None and data.zipcode is None and data.gender is None


def test_validate_registration_input_rejects_invalid_fields():
    data, errors = validate_registration_input(
        **_form(
            username="x",
            first_name="   ",
            last_name="",
            dob="not-a-date",
            email="not-an-email",
            phone="123",
            street="",
            state="N",
            zipcode="123",
            gender="Q",
            password="short",
            confirm_password="different",
        )
    )

    assert data is None
    text = " | ".join(errors)
    for expected in (
        "Username must be",
        "First name",
        "Last name",
        "date of birth",
        "email",
        "phone",
        "Street address",
        "State must be",
        "Zip code",
        "Gender must be",
        "at least 8",
        "do not match",
    ):
        assert expected.lower() in text.lower(), expected


def test_registration_age_limit_is_exactly_18():
    # Turns 18 on 2026-11-28: allowed. One day younger: rejected.
    _, ok = validate_registration_input(**_form(dob="2008-11-28"))
    _, too_young = validate_registration_input(**_form(dob="2008-11-29"))
    _, future = validate_registration_input(**_form(dob="2030-01-01"))

    assert ok == []
    assert any("at least 18" in e for e in too_young)
    assert any("valid date of birth" in e for e in future)


def test_session_settings_requires_secret_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("SESSION_SECRET_KEY", raising=False)

    with pytest.raises(RuntimeError, match="SESSION_SECRET_KEY"):
        get_session_settings()


def test_session_settings_reads_env_values(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SESSION_SECRET_KEY", "a-very-strong-production-secret-key")
    monkeypatch.setenv("SESSION_HTTPS_ONLY", "true")
    monkeypatch.setenv("SESSION_MAX_AGE", "7200")

    settings = get_session_settings()
    assert settings.secret_key == "a-very-strong-production-secret-key"
    assert settings.https_only is True
    assert settings.max_age == 7200
    assert settings.same_site == "lax"
