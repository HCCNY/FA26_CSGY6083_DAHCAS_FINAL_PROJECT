from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.security import hash_password
from main import app
from tests.fake_mysql import FakeAuthDatabase
from tests.helpers import login


@pytest.fixture
def fake_db():
    db = FakeAuthDatabase()
    db.seed_customer(username="maya.cruiser", password_hash=hash_password("CustomerPass!1"))
    db.seed_admin(username="admin", password_hash=hash_password("AdminPass!1"))
    with patch("app.database.session.get_connection", side_effect=db.connect):
        yield db


@pytest.fixture
def customer_client(fake_db):
    client = TestClient(app)
    assert login(client, "maya.cruiser", "CustomerPass!1").status_code == 303
    return client


@pytest.fixture
def admin_client(fake_db):
    client = TestClient(app)
    assert login(client, "admin", "AdminPass!1").status_code == 303
    return client


def test_user_dashboard_page(customer_client):
    response = customer_client.get("/dashboard")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Your trips" in response.text
    assert "Sign Out" in response.text
    assert 'href="/logout"' in response.text


def test_admin_dashboard_page(admin_client):
    response = admin_client.get("/admin/dashboard")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Admin dashboard" in response.text
    assert "Manage bookings" in response.text


def test_admin_cruise_trip_management_page(admin_client):
    response = admin_client.get("/admin/cruise-trips")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Create cruise itineraries" in response.text
    assert "Start date" in response.text
    assert "End date" in response.text
    assert "Itinerary" in response.text
    assert 'id="trip-list-message"' in response.text
    assert 'src="../static/cruise-trips.js?v=11"' in response.text
    assert 'id="trip-diagnostics"' not in response.text
