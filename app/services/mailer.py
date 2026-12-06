"""Send plain-text email through an SMTP server (Mailtrap's sandbox for the demo).

Settings come from .env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, MAIL_FROM and
SMTP_STARTTLS. If SMTP_HOST is blank nothing can be sent: callers get MailNotConfiguredError
and must NOT fall back to showing the message (that would let anyone reset an account).
"""

import os
import smtplib
import ssl
from email.message import EmailMessage

SMTP_TIMEOUT_SECONDS = 10


class MailError(Exception):
    """The email could not be sent."""


class MailNotConfiguredError(MailError):
    """SMTP_HOST (or MAIL_FROM) is not set in .env."""


def send_email(to_address: str, subject: str, body: str) -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    sender = os.getenv("MAIL_FROM", "").strip()
    if not host or not sender:
        raise MailNotConfiguredError("SMTP_HOST and MAIL_FROM must be set in .env.")
    try:
        port = int(os.getenv("SMTP_PORT", "2525"))
    except ValueError as exc:
        raise MailNotConfiguredError("SMTP_PORT must be a number.") from exc
    user = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")
    use_tls = os.getenv("SMTP_STARTTLS", "true").strip().lower() != "false"

    message = EmailMessage()
    message["From"] = sender
    message["To"] = to_address
    message["Subject"] = subject
    # Plain 7-bit text (not quoted-printable), so a long link is never wrapped or re-encoded.
    message.set_content(body, cte="7bit")

    try:
        with smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
            smtp.ehlo()
            if use_tls:
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            if user:
                smtp.login(user, password)
            smtp.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"Could not send the email: {exc}") from exc
