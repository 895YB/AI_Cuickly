"""Plain-text email over SMTP. Alerts carry amounts and links only, never credentials."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

log = logging.getLogger(__name__)


def _send(recipients: list[str], subject: str, body: str) -> None:
    settings = get_settings()
    assert settings.smtp_host  # checked by the caller
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = settings.smtp_from  # recipients go in Bcc so members never see each other
    message["Bcc"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_user and settings.smtp_password:
            smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        smtp.send_message(message)


async def send_email(recipients: list[str], subject: str, body: str) -> str:
    """Returns a delivery status: sent | not_configured | no_recipients | failed."""
    if not get_settings().smtp_host:
        return "not_configured"
    if not recipients:
        return "no_recipients"
    try:
        await asyncio.to_thread(_send, recipients, subject, body)
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("alert email failed: %s", type(exc).__name__)
        return "failed"
    return "sent"
