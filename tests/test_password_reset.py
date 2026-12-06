"""Forgot-password tests: same answer for everyone, email-only delivery, one-time tokens."""

import html
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.api.routes import password_reset as routes
from app.core.throttle import RateLimiter
from app.repositories import password_reset_repository as repo
from app.services import mailer
from main import app
from tests.helpers import extract_csrf_token


@pytest.fixture
def client():
    routes.request_limiter = RateLimiter(max_events=5, per_seconds=900)
    return TestClient(app)


def _ask(client, username="maria.gonzalez", email="maria@example.com"):
    token = extract_csrf_token(client.get("/forgot-password").text)
    return client.post(
        "/forgot-password",
        data={"username": username, "email": email, "csrf_token": token},
    )


def test_matching_and_non_matching_requests_get_the_same_page(client):
    with patch.object(routes, "find_customer_login", side_effect=[7, None]), \
         patch.object(routes, "create_reset_token", return_value="tok"), \
         patch.object(routes, "send_email") as send:
        match = _ask(client)
        miss = _ask(client, username="nobody", email="nobody@example.com")
    assert match.status_code == miss.status_code == 200
    assert routes.SAME_ANSWER in html.unescape(match.text) and routes.SAME_ANSWER in html.unescape(miss.text)
    assert send.call_count == 1  # only the matching one sends an email


def test_link_goes_by_email_only_never_into_the_page(client):
    with patch.object(routes, "find_customer_login", return_value=7), \
         patch.object(routes, "create_reset_token", return_value="SECRET-TOKEN"), \
         patch.object(routes, "send_email") as send:
        response = _ask(client)
    assert "SECRET-TOKEN" not in response.text
    to_address, _subject, body = send.call_args.args
    assert to_address == "maria@example.com"
    assert "/reset-password?token=SECRET-TOKEN" in body


def test_failed_email_still_gives_the_same_answer_and_logs_no_link(client, caplog):
    with patch.object(routes, "find_customer_login", return_value=7), \
         patch.object(routes, "create_reset_token", return_value="SECRET-TOKEN"), \
         patch.object(routes, "send_email", side_effect=mailer.MailNotConfiguredError("off")):
        response = _ask(client)
    assert response.status_code == 200 and routes.SAME_ANSWER in html.unescape(response.text)
    assert "SECRET-TOKEN" not in caplog.text


def test_requests_over_the_limit_look_normal_but_are_not_processed(client):
    with patch.object(routes, "find_customer_login", return_value=7) as find, \
         patch.object(routes, "create_reset_token", return_value="t"), \
         patch.object(routes, "send_email"):
        responses = [_ask(client) for _ in range(7)]
    assert all(r.status_code == 200 and routes.SAME_ANSWER in html.unescape(r.text) for r in responses)
    assert find.call_count == 5


def test_blank_fields_are_rejected_and_csrf_is_required(client):
    token = extract_csrf_token(client.get("/forgot-password").text)
    blank = client.post("/forgot-password", data={"username": "", "email": "", "csrf_token": token})
    assert blank.status_code == 400
    no_csrf = client.post("/forgot-password", data={"username": "a", "email": "b@c.d"})
    assert no_csrf.status_code == 403


def test_reset_page_rejects_an_invalid_token(client):
    with patch.object(routes, "token_is_valid", return_value=False):
        page = client.get("/reset-password?token=nope")
    assert page.status_code == 400 and "isn't valid" in page.text
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "nope" not in page.text


def test_reset_page_shows_the_form_for_a_valid_token(client):
    with patch.object(routes, "token_is_valid", return_value=True):
        page = client.get("/reset-password?token=good")
    assert page.status_code == 200 and 'name="new_password"' in page.text


def _reset(client, **fields):
    token = extract_csrf_token(client.get("/login").text)
    data = {"token": "good", "new_password": "BrandNewPass!2026",
            "confirm_password": "BrandNewPass!2026", "csrf_token": token}
    data.update(fields)
    return client.post("/reset-password", data=data, follow_redirects=False)


def test_valid_reset_saves_a_bcrypt_hash_and_redirects_to_login(client):
    with patch.object(routes, "redeem_token", return_value=True) as redeem:
        response = _reset(client)
    assert response.status_code == 303 and response.headers["location"] == "/login?reset=1"
    token, new_hash = redeem.call_args.args
    assert token == "good" and new_hash.startswith("$2") and "BrandNewPass" not in new_hash


def test_used_or_expired_token_is_refused(client):
    with patch.object(routes, "redeem_token", return_value=False):
        response = _reset(client)
    assert response.status_code == 400 and "isn't valid" in response.text


def test_weak_or_mismatched_password_is_refused_without_using_the_token(client):
    with patch.object(routes, "redeem_token") as redeem:
        short = _reset(client, new_password="short", confirm_password="short")
        mismatch = _reset(client, confirm_password="Different!2026")
    assert short.status_code == mismatch.status_code == 400
    redeem.assert_not_called()


def test_reset_needs_a_csrf_token(client):
    response = client.post("/reset-password", data={"token": "x", "new_password": "a" * 10,
                                                    "confirm_password": "a" * 10})
    assert response.status_code == 403


def test_login_page_links_to_forgot_password_and_shows_the_notice(client):
    page = client.get("/login?reset=1")
    assert 'href="/forgot-password"' in page.text and "password was changed" in page.text


def test_mailer_refuses_when_not_configured(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "")
    with pytest.raises(mailer.MailNotConfiguredError):
        mailer.send_email("a@b.c", "s", "b")


def test_mailer_uses_starttls_login_and_sends(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_PORT", "2525")
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    monkeypatch.setenv("MAIL_FROM", "no-reply@example.test")
    monkeypatch.delenv("SMTP_STARTTLS", raising=False)
    with patch("app.services.mailer.smtplib.SMTP") as smtp_class:
        smtp = smtp_class.return_value.__enter__.return_value
        mailer.send_email("a@b.c", "Subject", "Body")
    smtp_class.assert_called_once_with("smtp.example.test", 2525, timeout=10)
    smtp.starttls.assert_called_once()
    smtp.login.assert_called_once_with("u", "p")
    sent = smtp.send_message.call_args.args[0]
    assert sent["To"] == "a@b.c" and sent["Subject"] == "Subject"


def test_token_is_stored_only_as_a_hash():
    assert len(repo.hash_token("abc")) == 64 and repo.hash_token("abc") != "abc"


def test_rate_limiter_blocks_after_the_limit_per_client():
    limiter = RateLimiter(max_events=2, per_seconds=60)
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a")
    assert limiter.allow("b")


def test_reset_token_is_hidden_in_the_access_log():
    import logging

    from main import _HideResetToken

    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0,
        '%s - "%s %s HTTP/%s" %d', ("1.2.3.4", "GET", "/reset-password?token=SECRET123&x=1", "1.1", 200), None,
    )
    _HideResetToken().filter(record)
    assert "SECRET123" not in record.getMessage() and "token=[hidden]" in record.getMessage()


def test_each_outcome_is_logged_without_the_token(client, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="uvicorn.error")
    with patch.object(routes, "find_customer_login", side_effect=[None, 7, 7, 7]), \
         patch.object(routes, "create_reset_token", side_effect=[None, "SECRET-TOKEN", "SECRET-TOKEN"]), \
         patch.object(routes, "send_email", side_effect=[None, mailer.MailError("boom")]):
        _ask(client, "nobody", "x@example.com")      # no match
        _ask(client)                                 # cooldown (token None)
        _ask(client)                                 # sent
        _ask(client)                                 # mail error
    log = caplog.text
    assert "no customer login matches" in log
    assert "already made in the last" in log
    assert "email sent to m***@example.com" in log
    assert "was NOT sent: Could not send" not in log and "was NOT sent: boom" in log
    assert "SECRET-TOKEN" not in log and "maria@example.com" not in log
