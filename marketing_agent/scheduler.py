"""
Demo scheduling and automatic follow-up cycle for the Marketing &
Outreach Agent.

schedule_demo() just logs a 'demo_scheduled' CRM event with the proposed
date/detail in it — there is no calendar/scheduling integration
anywhere in this repo (no Google Calendar / Calendly connector), so this
does not claim to actually book anything on a real calendar. It's
honestly scoped to "record that a demo was scheduled," which is what
crm.engagement_history() then surfaces.
"""
import logging
from dataclasses import dataclass
from typing import Callable

from marketing_agent import crm, email as email_mod

logger = logging.getLogger(__name__)


def schedule_demo(get_cursor: Callable, contact_id: int, proposed_date: str, notes: str = "") -> int:
    detail = f"proposed date: {proposed_date}" + (f" — {notes}" if notes else "")
    return crm.log_event(get_cursor, contact_id, "demo_scheduled", detail)


@dataclass
class FollowupOutcome:
    contact_id: int
    county: str
    sent: bool
    detail: str


def run_followup_cycle(
    get_cursor: Callable,
    followup_after_days: int,
    sender: str | None,
    password: str | None,
    smtp_server: str,
    smtp_port: int,
    dry_run: bool = True,
) -> list[FollowupOutcome]:
    stale = crm.stale_contacts(get_cursor, followup_after_days)
    outcomes = []

    for contact in stale:
        if not contact.get("contact_email"):
            outcomes.append(FollowupOutcome(contact["id"], contact["county"], False, "no contact_email on file"))
            continue

        body = email_mod.generate_email(contact["county"], contact.get("contact_name"))
        # generate_email() returns a "Subject: ...\n\n<body>" block (same
        # convention as pipeline.utils.alert_service) — split it back out
        # since send_email() takes subject/body separately.
        subject_line, _, message_body = body.partition("\n\n")
        subject = subject_line.removeprefix("Subject: ").strip()

        result = email_mod.send_email(
            contact["contact_email"], subject, message_body, sender, password,
            smtp_server, smtp_port, dry_run=dry_run,
        )
        crm.log_event(get_cursor, contact["id"], "follow_up_sent" if result.success else "note",
                       detail=result.detail)
        outcomes.append(FollowupOutcome(contact["id"], contact["county"], result.success, result.detail))

    logger.info("run_followup_cycle: %d stale contact(s) processed", len(outcomes))
    return outcomes
