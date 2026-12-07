"""Role-based access tests for anonymous visitors, customers and admins."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.security import hash_password
from main import app
from tests.fake_mysql import FakeAuthDatabase
from tests.helpers import login

LOCKED_ROUTES = (
    ("post", "/create_trip"),
    ("post", "/create_port"),
    ("post", "/create_port_stop"),
    ("delete", "/delete_trip/999999"),
    ("delete", "/delete_port/999999"),
    ("delete", "/delete_port_stop/999999/1"),
    ("patch", "/api/admin/trips/999999/dates"),
    ("patch", "/api/admin/trips/999999/stops/1"),
    ("delete", "/api/admin/trips/999999/stops/1"),
)

ADMIN_PAGES = ("/admin/dashboard", "/admin/cruise-trips", "/admin/bookings", "/admin/customers", "/admin/ships", "/admin/ports", "/admin/insights")


@pytest.fixture
def fake_db():
    db = FakeAuthDatabase()
    db.seed_customer(
        username="maya.cruiser",
        first_name="Maya",
        last_name="Cruiser",
        password_hash=hash_password("CustomerPass!1"),
    )
    db.seed_admin(username="admin", password_hash=hash_password("AdminPass!1"))
    with patch("app.database.session.get_connection", side_effect=db.connect):
        yield db


def test_anonymous_visitors_are_sent_to_login_or_rejected(fake_db):
    client = TestClient(app)

    for page in ("/dashboard", "/account", *ADMIN_PAGES):
        response = client.get(page, follow_redirects=False)
        assert response.status_code == 303, page
        assert response.headers["location"] == "/login", page

    assert client.get("/auth/me").status_code == 401
    assert client.get("/api/admin/status").status_code == 401
    assert client.get("/api/admin/bookings").status_code == 401
    assert client.get("/api/admin/bookings/1/edit-options").status_code == 401
    assert client.put("/api/admin/bookings/1", json={"stateroom_id": 1}).status_code == 401
    assert client.get("/api/admin/trips").status_code == 401
    assert client.get("/api/my-bookings/1/edit-options").status_code == 401
    assert client.put("/api/my-bookings/1", json={"stateroom_id": 1}).status_code == 401
    assert client.get("/api/admin/customers").status_code == 401
    assert client.delete("/api/admin/customers/1").status_code == 401
    assert client.put("/api/admin/customers/1", json={}).status_code == 401
    assert client.delete("/api/admin/bookings/1").status_code == 401
    assert client.get("/api/admin/ships").status_code == 401
    assert client.get("/api/admin/ports").status_code == 401
    assert client.get("/api/admin/insights").status_code == 401
    assert client.post("/api/admin/ships", json={}).status_code == 401
    assert client.delete("/api/admin/ships/1").status_code == 401


def test_customer_can_use_customer_pages_but_not_admin_pages(fake_db):
    client = TestClient(app)
    login_resp = login(client, "maya.cruiser", "CustomerPass!1")
    assert login_resp.status_code == 303
    assert login_resp.headers["location"] == "/dashboard"

    assert client.get("/dashboard").status_code == 200
    assert client.get("/auth/me").json()["role"] == "CUSTOMER"

    for page in ADMIN_PAGES:
        assert client.get(page, follow_redirects=False).status_code == 403, page
    assert client.get("/api/admin/status").status_code == 403
    assert client.get("/api/admin/bookings").status_code == 403
    assert client.get("/api/admin/bookings/1/edit-options").status_code == 403
    assert client.put("/api/admin/bookings/1", json={"stateroom_id": 1}).status_code == 403
    assert client.get("/api/admin/trips").status_code == 403
    assert client.get("/api/admin/customers").status_code == 403
    assert client.delete("/api/admin/customers/1").status_code == 403
    assert client.put("/api/admin/customers/1", json={}).status_code == 403
    assert client.delete("/api/admin/bookings/1").status_code == 403
    assert client.get("/api/admin/ships").status_code == 403
    assert client.get("/api/admin/ports").status_code == 403
    assert client.get("/api/admin/insights").status_code == 403
    assert client.post("/api/admin/ships", json={}).status_code == 403
    assert client.delete("/api/admin/ships/1").status_code == 403


def test_create_and_delete_routes_are_admin_only(fake_db):
    """Signed-out visitors get 401 and customers get 403, before any data is touched."""
    anonymous = TestClient(app)
    for method, path in LOCKED_ROUTES:
        assert anonymous.request(method, path, json={}).status_code == 401, path

    customer = TestClient(app)
    assert login(customer, "maya.cruiser", "CustomerPass!1").status_code == 303
    for method, path in LOCKED_ROUTES:
        assert customer.request(method, path, json={}).status_code == 403, path


def test_admin_can_use_admin_pages(fake_db):
    client = TestClient(app)
    login_resp = login(client, "admin", "AdminPass!1")
    assert login_resp.status_code == 303
    assert login_resp.headers["location"] == "/admin/dashboard"

    for page in ADMIN_PAGES:
        assert client.get(page).status_code == 200, page
    assert client.get("/dashboard").status_code == 200  # admin dashboard links to it

    assert client.get("/api/admin/status").json() == {
        "status": "authorized",
        "user_id": 2,
        "username": "admin",
        "role": "ADMIN",
    }
    me = client.get("/auth/me").json()
    assert me["role"] == "ADMIN"
    assert me["customer_id"] is None


def test_logged_in_users_skip_the_login_page(fake_db):
    client = TestClient(app)
    login(client, "maya.cruiser", "CustomerPass!1")

    response = client.get("/login", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard"


def test_deleted_user_session_is_invalidated(fake_db):
    client = TestClient(app)
    assert login(client, "maya.cruiser", "CustomerPass!1").status_code == 303
    assert client.get("/auth/me").status_code == 200

    # Simulate the account being deleted while the cookie still exists.
    fake_db.users.clear()

    assert client.get("/auth/me").status_code == 401
    assert client.get("/dashboard", follow_redirects=False).status_code == 303
