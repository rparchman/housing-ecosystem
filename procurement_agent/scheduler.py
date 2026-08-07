"""
Deadline and follow-up tracking for the Procurement Automation Agent.

upcoming_deadlines() reuses the real `offers.deadline_at` column
(same one scheduler/reminder_jobs.py's offer-deadline job already
consumes) — read-only, not a second reminder system.

stalled_offers() is the genuinely new signal this agent adds: offers
that have sat in submitted/under_review for longer than
STALLED_OFFER_DAYS with no decision — a staffing/process gap distinct
from an approaching deadline, and not covered by any existing job.
"""
import logging
from dataclasses import dataclass
from typing import Callable, Optional

from pipeline.utils.alert_service import AlertService

logger = logging.getLogger(__name__)


def upcoming_deadlines(get_cursor: Callable, days_ahead: int) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, parcel_id, applicant_name, applicant_email, program, status, deadline_at
            FROM offers
            WHERE deadline_at IS NOT NULL
              AND deadline_at BETWEEN now() AND now() + (%(days)s || ' days')::interval
              AND status IN ('submitted', 'under_review', 'scored')
            ORDER BY deadline_at ASC
            """,
            {"days": days_ahead},
        )
        return cur.fetchall()


def stalled_offers(get_cursor: Callable, stalled_days: int) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, parcel_id, applicant_name, applicant_email, program, status, submitted_at
            FROM offers
            WHERE status IN ('submitted', 'under_review')
              AND submitted_at < now() - (%(days)s || ' days')::interval
            ORDER BY submitted_at ASC
            """,
            {"days": stalled_days},
        )
        return cur.fetchall()


@dataclass
class FollowupResult:
    offer_id: int
    notified: bool


def send_followups(stalled: list[dict], alert: AlertService) -> list[FollowupResult]:
    """
    AlertService.notify() already no-ops silently on any channel that
    isn't configured (see pipeline/utils/alert_service.py) — this always
    "sends" in the sense of calling it, but whether anything actually
    goes anywhere depends on SLACK_WEBHOOK/EMAIL_* being set, same as
    every other agent's use of AlertService in this repo.
    """
    results = []
    for offer in stalled:
        title = f"[procurement-agent] offer #{offer['id']} stalled ({offer['status']})"
        body = (
            f"Offer #{offer['id']} for parcel {offer['parcel_id']} ({offer['program']}) "
            f"has been '{offer['status']}' since {offer['submitted_at']} with no decision."
        )
        alert.notify(title, body)
        results.append(FollowupResult(offer_id=offer["id"], notified=True))
    logger.info("send_followups: notified on %d stalled offer(s)", len(results))
    return results
