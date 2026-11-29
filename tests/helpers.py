"""Small helpers shared by the login tests."""

import re

from fastapi.testclient import TestClient


def extract_csrf_token(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None, "CSRF token hidden input not found in HTML response."
    return match.group(1)


def login(client: TestClient, username: str, password: str):
    """Open the login page (to get a CSRF token), then submit the form."""
    csrf_token = extract_csrf_token(client.get("/login").text)
    return client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": csrf_token},
        follow_redirects=False,
    )


def registration_form(csrf_token: str, **overrides: str) -> dict[str, str]:
    """A valid registration form; pass keyword arguments to change single fields."""
    form = {
        "username": "jane.sailor",
        "first_name": "Jane",
        "last_name": "Sailor",
        "dob": "1990-05-17",
        "street": "123 Pier Street",
        "city": "New York",
        "state": "ny",
        "zipcode": "10001",
        "country": "USA",
        "gender": "F",
        "nationality": "American",
        "email": "Jane.Sailor@Example.com",
        "phone": "+1 212-555-0142",
        "password": "CruisePassword!2026",
        "confirm_password": "CruisePassword!2026",
        "csrf_token": csrf_token,
    }
    form.update(overrides)
    return form
