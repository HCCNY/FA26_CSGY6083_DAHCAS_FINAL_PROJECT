"""End-to-end tests (with a fake MySQL) for registration, login, logout, CSRF, XSS, SQLi and headers."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.security import hash_password, verify_password
from main import app
from tests.fake_mysql import FakeAuthDatabase
from tests.helpers import extract_csrf_token, login, registration_form


@pytest.fixture
def fake_db():
    db = FakeAuthDatabase()
    with patch("app.database.session.get_connection", side_effect=db.connect):
        yield db


@pytest.fixture
def client(fake_db):
    return TestClient(app)


def test_home_page_preserved_and_sets_security_headers(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "Start your holiday with ADH Cruises" in response.text
    assert "/static/styles.css" in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_successful_customer_registration_creates_group_customer_and_login(client, fake_db):
    page = client.get("/register")
    assert page.status_code == 200
    csrf_token = extract_csrf_token(page.text)

    response = client.post(
        "/register", data=registration_form(csrf_token), follow_redirects=False
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/login?registered=1"
    # One transaction created all three rows together.
    assert len(fake_db.groups) == 1
    assert len(fake_db.customers) == 1
    assert len(fake_db.users) == 1
    assert fake_db.commits == 1

    customer = fake_db.customers[1]
    assert customer["GROUP_ID"] == 1
    assert customer["EMAIL"] == "jane.sailor@example.com"
    assert customer["STATE"] == "NY"  # upper-cased to satisfy the CHECK constraint

    account = fake_db.users[1]
    assert account["USERNAME"] == "jane.sailor"
    assert account["ROLE"] == "CUSTOMER"
    assert account["CUSTOMER_ID"] == 1
    assert account["PASSWORD_HASH"] != "CruisePassword!2026"
    assert verify_password("CruisePassword!2026", account["PASSWORD_HASH"])


def test_registration_rejects_duplicate_username_and_rolls_back(client, fake_db):
    fake_db.seed_customer(username="taken.name", password_hash=hash_password("ExistingPass!1"))
    csrf_token = extract_csrf_token(client.get("/register").text)

    response = client.post(
        "/register", data=registration_form(csrf_token, username="Taken.Name")
    )

    assert response.status_code == 409
    assert "already taken" in response.text.lower()
    # Nothing new was saved: still only the seeded group, customer and login.
    assert len(fake_db.groups) == 1
    assert len(fake_db.customers) == 1
    assert len(fake_db.users) == 1
    assert fake_db.rollbacks == 1


def test_registration_rejects_invalid_input(client, fake_db):
    csrf_token = extract_csrf_token(client.get("/register").text)

    response = client.post(
        "/register",
        data=registration_form(
            csrf_token,
            username="a b",
            first_name="",
            email="bad-email",
            phone="12",
            state="New York",
            zipcode="12ab",
            password="short",
            confirm_password="mismatch",
        ),
    )

    assert response.status_code == 400
    assert "First name is required." in response.text
    assert "Please enter a valid email address" in response.text
    assert "State must be a 2-letter code" in response.text
    assert "Zip code must be 5 digits." in response.text
    assert "Passwords do not match." in response.text
    assert len(fake_db.customers) == 0
    assert len(fake_db.users) == 0
    assert fake_db.commits == 0


def test_registration_rejects_people_under_18(client, fake_db):
    csrf_token = extract_csrf_token(client.get("/register").text)

    response = client.post(
        "/register", data=registration_form(csrf_token, dob="2020-01-01")
    )

    assert response.status_code == 400
    assert "at least 18" in response.text
    assert len(fake_db.users) == 0


def test_customer_login_dashboard_and_logout_flow(client, fake_db):
    fake_db.seed_customer(
        username="sam.voyager",
        first_name="Sam",
        last_name="Voyager",
        email="sam@example.com",
        password_hash=hash_password("VoyagePass!2026"),
    )

    login_page = client.get("/login")
    assert login_page.status_code == 200
    assert login_page.headers["cache-control"] == "no-store"

    login_resp = login(client, "SAM.Voyager", "VoyagePass!2026")
    assert login_resp.status_code == 303
    assert login_resp.headers["location"] == "/dashboard"

    set_cookie_header = login_resp.headers.get("set-cookie", "").lower()
    assert "adh_session=" in set_cookie_header
    assert "httponly" in set_cookie_header
    assert "samesite=lax" in set_cookie_header
    assert fake_db.users[1]["LAST_LOGIN_AT"] is not None

    assert client.get("/auth/me").json() == {
        "user_id": 1,
        "username": "sam.voyager",
        "role": "CUSTOMER",
        "customer_id": 1,
        "group_id": 1,
        "first_name": "Sam",
        "last_name": "Voyager",
    }
    assert client.get("/dashboard").status_code == 200

    # The home page now shows the signed-in name and a CSRF-protected Log Out button.
    home = client.get("/")
    assert "Signed in as Sam Voyager" in home.text
    logout_resp = client.post(
        "/logout",
        data={"csrf_token": extract_csrf_token(home.text)},
        follow_redirects=False,
    )
    assert logout_resp.status_code == 303
    assert logout_resp.headers["location"] == "/login?logged_out=1"
    assert client.get("/auth/me").status_code == 401


def test_admin_login_goes_to_admin_dashboard(client, fake_db):
    fake_db.seed_admin(username="admin", password_hash=hash_password("AdminPass!2026"))

    resp = login(client, "admin", "AdminPass!2026")

    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/dashboard"
    assert client.get("/auth/me").json()["role"] == "ADMIN"


def test_sign_out_link_used_by_dashboard_pages_ends_the_session(client, fake_db):
    fake_db.seed_customer(username="link.user", password_hash=hash_password("LinkPass!2026"))
    assert login(client, "link.user", "LinkPass!2026").status_code == 303

    resp = client.get("/logout", follow_redirects=False)

    assert resp.status_code == 303
    assert resp.headers["location"] == "/login?logged_out=1"
    assert client.get("/auth/me").status_code == 401


def test_login_rejects_invalid_credentials(client, fake_db):
    fake_db.seed_customer(username="sam.voyager", password_hash=hash_password("CorrectPass!2026"))
    csrf_token = extract_csrf_token(client.get("/login").text)

    wrong_pw = client.post(
        "/login",
        data={"username": "sam.voyager", "password": "WrongPassword!2026", "csrf_token": csrf_token},
    )
    assert wrong_pw.status_code == 401
    assert "Invalid username or password." in wrong_pw.text
    assert client.get("/auth/me").status_code == 401

    unknown_user = client.post(
        "/login",
        data={"username": "nobody", "password": "AnyPassword!2026", "csrf_token": csrf_token},
    )
    assert unknown_user.status_code == 401
    # Same message either way, so attackers cannot discover which usernames exist.
    assert "Invalid username or password." in unknown_user.text


def test_sql_injection_attempt_cannot_bypass_login(client, fake_db):
    fake_db.seed_admin(username="admin", password_hash=hash_password("AdminSecret!2026"))
    csrf_token = extract_csrf_token(client.get("/login").text)
    sqli_payload = "' OR '1'='1' -- "

    resp = client.post(
        "/login",
        data={"username": sqli_payload, "password": "' OR '1'='1", "csrf_token": csrf_token},
    )

    assert resp.status_code == 401
    assert client.get("/auth/me").status_code == 401
    assert len(fake_db.executed_queries) >= 1
    for sql, params, prepared in fake_db.executed_queries:
        assert prepared is True
        assert sqli_payload not in sql
        assert params is not None


def test_xss_payload_is_html_escaped_in_rendered_pages(client, fake_db):
    xss_name = "<script>alert('xss')</script>"
    csrf_token = extract_csrf_token(client.get("/register").text)

    reg_resp = client.post(
        "/register",
        data=registration_form(
            csrf_token,
            username="xss.user",
            first_name=xss_name,
            last_name="<b>Bold</b>",
            street='<img src=x onerror="alert(1)"> 123 Pier',
        ),
        follow_redirects=False,
    )
    assert reg_resp.status_code == 303
    assert login(client, "xss.user", "CruisePassword!2026").status_code == 303

    home_html = client.get("/").text
    assert xss_name not in home_html
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in home_html
    assert "<b>Bold</b>" not in home_html


def test_registration_form_keeps_typed_values_but_never_the_password(client, fake_db):
    csrf_token = extract_csrf_token(client.get("/register").text)

    response = client.post(
        "/register",
        data=registration_form(csrf_token, city="Boston", confirm_password="different"),
    )

    assert response.status_code == 400
    assert 'value="Boston"' in response.text
    assert "CruisePassword!2026" not in response.text


def test_csrf_protection_blocks_missing_or_forged_tokens(client, fake_db):
    fake_db.seed_customer(username="csrf.tester", password_hash=hash_password("SafePass!2026"))

    # Missing CSRF token on register
    form = registration_form("ignored")
    del form["csrf_token"]
    assert client.post("/register", data=form).status_code == 403

    # Forged CSRF token on login
    client.get("/login")
    login_bad_csrf = client.post(
        "/login",
        data={"username": "csrf.tester", "password": "SafePass!2026", "csrf_token": "forged-token-value"},
    )
    assert login_bad_csrf.status_code == 403

    # Valid login, then forged CSRF token on logout
    assert login(client, "csrf.tester", "SafePass!2026").status_code == 303
    logout_bad_csrf = client.post("/logout", data={"csrf_token": "wrong-token"})
    assert logout_bad_csrf.status_code == 403
    # Session must still be active because logout was blocked.
    assert client.get("/auth/me").status_code == 200
