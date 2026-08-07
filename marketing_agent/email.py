"""
Personalized outreach email generation and sending.

generate_email() is the same style of plain str.format() template
substitution procurement_agent/generator.py uses for proposals/contracts
— generic, not claiming any specific marketing copy is "correct" for
every county, since no real marketing content/brand voice exists in
this repo to draw from beyond a reasonable generic default.

send_email() reuses the SMTP_SSL pattern from
pipeline.utils.alert_service.AlertService.send_email but is
parameterized on recipient (AlertService's version always sends to one
fixed EMAIL_RECIPIENT — an internal ops inbox, not usable for per-county
outreach).
"""
import logging
import smtplib
import ssl
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_OUTREACH_TEMPLATE = """\
Subject: Modernizing {county} County's land bank operations

Hi {contact_name},

I wanted to reach out because {county} County came up as a place where
a modern land bank platform could help streamline parcel intake,
disposition workflows, and public transparency — the same kind of
system we've built out for other Michigan counties.

Would you be open to a short demo? Happy to work around your schedule.

Best,
Housing Ecosystem Land Bank Platform Team
"""


def generate_email(county: str, contact_name: Optional[str], template: Optional[str] = None) -> str:
    context = {"county": county, "contact_name": contact_name or "there"}
    return (template or DEFAULT_OUTREACH_TEMPLATE).format(**context)


@dataclass
class SendResult:
    recipient: str
    success: bool
    detail: str
    dry_run: bool = False


def send_email(
    recipient: str,
    subject: str,
    body: str,
    sender: Optional[str],
    password: Optional[str],
    smtp_server: str,
    smtp_port: int,
    dry_run: bool = True,
) -> SendResult:
    if not (sender and password):
        return SendResult(recipient=recipient, success=False,
                           detail="EMAIL_SENDER/EMAIL_PASSWORD not configured — cannot send")

    if dry_run:
        logger.info("[dry_run] would send outreach email to %s: %r", recipient, subject)
        return SendResult(recipient=recipient, success=True, dry_run=True, detail="dry_run: no email sent")

    message = f"Subject: {subject}\n\n{body}"
    try:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(smtp_server, smtp_port, context=context) as server:
            server.login(sender, password)
            server.sendmail(sender, recipient, message)
    except (smtplib.SMTPException, OSError) as e:
        logger.exception("send_email: failed to send to %s", recipient)
        return SendResult(recipient=recipient, success=False, detail=f"send failed: {e}")

    return SendResult(recipient=recipient, success=True, detail="sent")
