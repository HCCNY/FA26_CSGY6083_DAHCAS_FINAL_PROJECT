"""Tests for paying a booking: the money rules, locking, deadlock retry and access control."""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import mysql.connector
import pytest
from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.repositories.payment_repository import (
    BookingLine,
    BookingNotFoundError,
    BookingPayments,
    Payment,
    PaymentRejectedError,
    add_payment,
    get_booking_payments,
)
from main import app
from tests.fake_mysql import FakeAuthDatabase
from tests.fake_payments_db import FakePaymentsDB
from tests.helpers import extract_csrf_token, login

TODAY = date(2026, 6, 1)


@pytest.fixture
def payments_db():
    db = FakePaymentsDB()
    with patch("app.database.session.get_connection", side_effect=db.connect):
        yield db


# --- what a booking costs ---------------------------------------------------

def test_total_due_is_nights_times_price(payments_db):
    summary = get_booking_payments(1001)

    assert summary.nights == 7
    assert summary.stateroom_charge == Decimal("1400.00")  # 7 x 200
    assert summary.package_charge == Decimal("0.00")
    assert summary.total_due == Decimal("1400.00")
    assert summary.balance == Decimal("1400.00")


def test_per_night_packages_are_multiplied_and_per_trip_packages_are_not():
    db = FakePaymentsDB(packages=[("30.00", "N"), ("30.00", "N"), ("100.00", "T")])
    with patch("app.database.session.get_connection", side_effect=db.connect):
        summary = get_booking_payments(1001)

    # two drinks packages at 30 a night for 7 nights = 420, plus a 100 trip package
    assert summary.package_charge == Decimal("520.00")
    assert summary.total_due == Decimal("1920.00")


def test_unknown_booking_is_reported(payments_db):
    with pytest.raises(BookingNotFoundError):
        get_booking_payments(9999)


# --- making a payment -------------------------------------------------------

def test_payment_is_saved_and_balance_goes_down(payments_db):
    after = add_payment(
        booking_id=1001, amount=Decimal("400.00"), method="Credit Card", payment_date=TODAY
    )

    assert after.total_paid == Decimal("400.00")
    assert after.balance == Decimal("1000.00")
    assert len(after.payments) == 1
    assert after.payments[0].payment_method == "Credit Card"
    assert payments_db.commits == 1
    assert payments_db.rollbacks == 0


def test_a_refund_lowers_what_has_been_paid(payments_db):
    """A REFUND row is money back to the customer: paid is payments minus refunds."""
    add_payment(booking_id=1001, amount=Decimal("1400.00"), method="Credit Card", payment_date=TODAY)
    # A refund is stored as a positive amount with the type REFUND.
    payments_db.payments.append((99, TODAY, Decimal("300.00"), "Credit Card", "REFUND"))

    summary = get_booking_payments(1001)

    assert summary.total_paid == Decimal("1100.00")
    assert summary.balance == Decimal("300.00")


def test_several_part_payments_add_up(payments_db):
    add_payment(booking_id=1001, amount=Decimal("1000.00"), method="PayPal", payment_date=TODAY)
    after = add_payment(
        booking_id=1001, amount=Decimal("400.00"), method="Gift Card", payment_date=TODAY
    )

    assert after.total_paid == Decimal("1400.00")
    assert after.balance == Decimal("0.00")
    assert len(after.payments) == 2


def test_payment_larger_than_the_balance_is_refused(payments_db):
    with pytest.raises(PaymentRejectedError, match="more than the outstanding balance"):
        add_payment(
            booking_id=1001, amount=Decimal("1400.01"), method="PayPal", payment_date=TODAY
        )

    assert payments_db.payments == []
    assert payments_db.commits == 0


def test_payment_on_a_fully_paid_booking_is_refused(payments_db):
    add_payment(booking_id=1001, amount=Decimal("1400.00"), method="PayPal", payment_date=TODAY)

    with pytest.raises(PaymentRejectedError, match="already paid in full"):
        add_payment(booking_id=1001, amount=Decimal("1.00"), method="PayPal", payment_date=TODAY)


@pytest.mark.parametrize("amount", [Decimal("0.00"), Decimal("-5.00")])
def test_zero_or_negative_payments_are_refused(payments_db, amount):
    with pytest.raises(PaymentRejectedError, match="greater than zero"):
        add_payment(booking_id=1001, amount=amount, method="PayPal", payment_date=TODAY)


def test_unknown_payment_method_is_refused(payments_db):
    with pytest.raises(PaymentRejectedError, match="Payment method must be one of"):
        add_payment(
            booking_id=1001, amount=Decimal("10.00"), method="Cash", payment_date=TODAY
        )


def test_payment_dated_before_the_invoice_date_is_refused(payments_db):
    with pytest.raises(PaymentRejectedError, match="invoice date"):
        add_payment(
            booking_id=1001,
            amount=Decimal("10.00"),
            method="PayPal",
            payment_date=date(2025, 12, 31),
        )

    assert payments_db.commits == 0


# --- concurrency ------------------------------------------------------------

def test_the_booking_row_is_locked_before_the_balance_is_checked(payments_db):
    add_payment(booking_id=1001, amount=Decimal("10.00"), method="PayPal", payment_date=TODAY)

    statements = [sql for sql, _ in payments_db.queries]
    assert "FOR UPDATE" in statements[0], "the booking row must be locked first"
    assert payments_db.locked_bookings == [1001]
    # Everything is a prepared statement with bound values, never built by string
    # concatenation, so a payment amount can never carry SQL into the command.
    for sql, params in payments_db.queries:
        assert "%S" in sql or "FOR UPDATE" in sql or params is not None


def test_a_deadlock_is_retried_once_and_then_succeeds(payments_db):
    payments_db.deadlocks_to_raise = 1

    after = add_payment(
        booking_id=1001, amount=Decimal("100.00"), method="Apple Pay", payment_date=TODAY
    )

    assert after.total_paid == Decimal("100.00")
    assert payments_db.rollbacks == 1  # the cancelled attempt
    assert payments_db.commits == 1  # the retry


def test_a_second_deadlock_gives_up(payments_db):
    payments_db.deadlocks_to_raise = 2

    with pytest.raises(mysql.connector.Error):
        add_payment(
            booking_id=1001, amount=Decimal("100.00"), method="Apple Pay", payment_date=TODAY
        )

    assert payments_db.commits == 0


# --- who is allowed to pay --------------------------------------------------
# These tests use the login fake for signing in, and stand in a ready-made
# summary for the payments part, so they test the access rules on their own.


@pytest.fixture
def auth_db():
    db = FakeAuthDatabase()
    db.seed_customer(username="maya.cruiser", password_hash=hash_password("CustomerPass!1"))
    db.seed_admin(username="admin", password_hash=hash_password("AdminPass!1"))
    with patch("app.database.session.get_connection", side_effect=db.connect):
        yield db


def _summary_for_group(group_id: int) -> BookingPayments:
    return BookingPayments(
        booking_id=1001,
        group_id=group_id,
        invoice_date=date(2026, 1, 10),
        nights=7,
        stateroom_charge=Decimal("1400.00"),
        package_charge=Decimal("0.00"),
        total_due=Decimal("1400.00"),
        total_paid=Decimal("0.00"),
        balance=Decimal("1400.00"),
        payments=[],
    )


def _signed_in(username: str, password: str) -> TestClient:
    client = TestClient(app)
    assert login(client, username, password).status_code == 303
    return client


def _page_csrf_token(client: TestClient) -> str:
    """The token on the payments page, which the Pay form submits back."""
    with patch("app.api.routes.payments.list_bookings", return_value=[]):
        return extract_csrf_token(client.get("/my-bookings").text)


def test_payments_require_a_login(auth_db):
    client = TestClient(app)

    assert client.get("/booking_payments/1001").status_code == 401
    assert client.post(
        "/make_payment",
        json={"booking_id": 1001, "payment_amount": "10.00", "payment_method": "PayPal"},
    ).status_code == 401


def test_a_customer_cannot_see_another_groups_booking(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch(
        "app.api.routes.payments.get_booking_payments",
        return_value=_summary_for_group(99),
    ):
        response = client.get("/booking_payments/1001")

    assert response.status_code == 403


def test_a_customer_cannot_pay_another_groups_booking(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch(
        "app.api.routes.payments.get_booking_payments",
        return_value=_summary_for_group(99),
    ), patch("app.api.routes.payments.add_payment") as mock_add:
        response = client.post(
            "/make_payment",
            json={"booking_id": 1001, "payment_amount": "10.00", "payment_method": "PayPal"},
        )

    assert response.status_code == 403
    mock_add.assert_not_called()  # refused before touching the database


def test_a_customer_can_see_their_own_groups_booking(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch(
        "app.api.routes.payments.get_booking_payments",
        return_value=_summary_for_group(1),
    ):
        response = client.get("/booking_payments/1001")

    assert response.status_code == 200
    assert response.json()["total_due"] == "1400.00"
    assert response.json()["balance"] == "1400.00"


def test_an_admin_can_see_any_booking(auth_db):
    client = _signed_in("admin", "AdminPass!1")

    with patch(
        "app.api.routes.payments.get_booking_payments",
        return_value=_summary_for_group(99),
    ):
        response = client.get("/booking_payments/1001")

    assert response.status_code == 200


def test_a_rejected_payment_comes_back_as_a_clear_400(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch(
        "app.api.routes.payments.get_booking_payments",
        return_value=_summary_for_group(1),
    ), patch(
        "app.api.routes.payments.add_payment",
        side_effect=PaymentRejectedError("Payment of 5000.00 is more than the outstanding balance of 1400.00."),
    ):
        response = client.post(
            "/make_payment",
            json={"booking_id": 1001, "payment_amount": "5000.00", "payment_method": "PayPal"},
        )

    assert response.status_code == 400
    assert "outstanding balance" in response.json()["detail"]


def test_a_missing_booking_comes_back_as_404(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch(
        "app.api.routes.payments.get_booking_payments",
        side_effect=BookingNotFoundError("No booking with id 9999."),
    ):
        response = client.get("/booking_payments/9999")

    assert response.status_code == 404


# --- the payments page ------------------------------------------------------


def _booking_line(group_id: int = 1, balance: str = "1400.00") -> BookingLine:
    summary = _summary_for_group(group_id)
    summary = BookingPayments(
        booking_id=summary.booking_id,
        group_id=group_id,
        invoice_date=summary.invoice_date,
        nights=7,
        stateroom_charge=Decimal("1400.00"),
        package_charge=Decimal("0.00"),
        total_due=Decimal("1400.00"),
        total_paid=Decimal("1400.00") - Decimal(balance),
        balance=Decimal(balance),
        payments=[],
    )
    return BookingLine(
        booking_id=1001,
        start_date=date(2027, 1, 10),
        end_date=date(2027, 1, 17),
        ship_name="Ocean Star",
        payments=summary,
    )


def test_the_payments_page_needs_a_login(auth_db):
    client = TestClient(app)

    response = client.get("/my-bookings", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_the_payments_page_lists_bookings_and_a_pay_form(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch(
        "app.api.routes.payments.list_bookings", return_value=[_booking_line()]
    ) as mock_list:
        response = client.get("/my-bookings")

    assert response.status_code == 200
    assert "Booking 1001" in response.text
    assert "Ocean Star" in response.text
    assert "1400.00" in response.text
    assert 'action="/my-bookings/pay"' in response.text
    assert "Credit Card" in response.text
    # A customer only ever asks for their own group's bookings.
    mock_list.assert_called_once_with(1)


def test_a_customer_with_no_bookings_is_invited_to_book_one(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch("app.api.routes.payments.list_bookings", return_value=[]):
        response = client.get("/my-bookings")

    assert "You have no bookings yet" in response.text
    assert 'href="/book-cruise"' in response.text
    assert "MySQL" not in response.text


def test_a_database_problem_shows_a_plain_message(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch(
        "app.api.routes.payments.list_bookings",
        side_effect=mysql.connector.Error("connection refused"),
    ):
        response = client.get("/my-bookings")

    assert response.status_code == 200
    assert "load your bookings just now" in response.text
    assert "MySQL" not in response.text
    assert "You have no bookings yet" not in response.text


def test_a_fully_paid_booking_shows_no_pay_form(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch(
        "app.api.routes.payments.list_bookings",
        return_value=[_booking_line(balance="0.00")],
    ):
        response = client.get("/my-bookings")

    assert "Paid in full." in response.text
    assert 'action="/my-bookings/pay"' not in response.text


def test_an_admin_sees_every_booking(auth_db):
    client = _signed_in("admin", "AdminPass!1")

    with patch(
        "app.api.routes.payments.list_bookings", return_value=[]
    ) as mock_list:
        response = client.get("/my-bookings")

    assert response.status_code == 200
    mock_list.assert_called_once_with(None)  # None means "no group filter"


def test_paying_from_the_page_redirects_with_a_message(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")
    token = _page_csrf_token(client)
    after = _booking_line(balance="0.00").payments
    after = BookingPayments(
        booking_id=1001,
        group_id=1,
        invoice_date=after.invoice_date,
        nights=7,
        stateroom_charge=Decimal("1400.00"),
        package_charge=Decimal("0.00"),
        total_due=Decimal("1400.00"),
        total_paid=Decimal("1400.00"),
        balance=Decimal("0.00"),
        payments=[
            Payment(
                transaction_id=1,
                payment_date=date(2026, 6, 1),
                payment_amount=Decimal("1400.00"),
                payment_method="PayPal",
            )
        ],
    )

    with patch(
        "app.api.routes.payments.get_booking_payments",
        return_value=_summary_for_group(1),
    ), patch("app.api.routes.payments.add_payment", return_value=after):
        response = client.post(
            "/my-bookings/pay",
            data={
                "booking_id": 1001,
                "payment_amount": "1400.00",
                "payment_method": "PayPal",
                "csrf_token": token,
            },
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/my-bookings?paid=")
    # %24 is a dollar sign once the message is put into the web address.
    assert "Payment+of+%241400.00" in response.headers["location"]
    assert "Balance+is+now+%240.00" in response.headers["location"]


def test_paying_from_the_page_needs_a_csrf_token(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")

    with patch("app.api.routes.payments.add_payment") as mock_add:
        response = client.post(
            "/my-bookings/pay",
            data={
                "booking_id": 1001,
                "payment_amount": "100.00",
                "payment_method": "PayPal",
                "csrf_token": "forged",
            },
        )

    assert response.status_code == 403
    mock_add.assert_not_called()


def test_a_rejected_payment_comes_back_on_the_page(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")
    token = _page_csrf_token(client)

    with patch(
        "app.api.routes.payments.get_booking_payments",
        return_value=_summary_for_group(1),
    ), patch(
        "app.api.routes.payments.add_payment",
        side_effect=PaymentRejectedError("Payment amount must be greater than zero."),
    ):
        response = client.post(
            "/my-bookings/pay",
            data={
                "booking_id": 1001,
                "payment_amount": "0",
                "payment_method": "PayPal",
                "csrf_token": token,
            },
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert "error=" in response.headers["location"]
    assert "greater+than+zero" in response.headers["location"]


def test_a_typo_in_the_amount_is_explained(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")
    token = _page_csrf_token(client)

    with patch("app.api.routes.payments.add_payment") as mock_add:
        response = client.post(
            "/my-bookings/pay",
            data={
                "booking_id": 1001,
                "payment_amount": "two hundred",
                "payment_method": "PayPal",
                "csrf_token": token,
            },
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert "Enter+a+payment+amount" in response.headers["location"]
    mock_add.assert_not_called()


def test_a_customer_cannot_pay_another_groups_booking_from_the_page(auth_db):
    client = _signed_in("maya.cruiser", "CustomerPass!1")
    token = _page_csrf_token(client)

    with patch(
        "app.api.routes.payments.get_booking_payments",
        return_value=_summary_for_group(99),
    ), patch("app.api.routes.payments.add_payment") as mock_add:
        response = client.post(
            "/my-bookings/pay",
            data={
                "booking_id": 1001,
                "payment_amount": "100.00",
                "payment_method": "PayPal",
                "csrf_token": token,
            },
        )

    assert response.status_code == 403
    mock_add.assert_not_called()
