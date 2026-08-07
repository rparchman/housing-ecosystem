"""
Reminder / reporting jobs that query Postgres directly (unlike the GIS
agents in pipeline/agents/, which work off local JSON files). Registered
in scheduler_service.py.
"""
import logging

from api.db import get_cursor

logger = logging.getLogger(__name__)


def offer_deadline_reminders(alert, days_ahead: int = 3) -> int:
    """
    Alerts on open offers whose deadline_at falls within the next
    `days_ahead` days. Returns the count found.
    """
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, parcel_id, applicant_name, applicant_email, deadline_at
            FROM offers
            WHERE status IN ('submitted', 'under_review', 'scored')
              AND deadline_at IS NOT NULL
              AND deadline_at BETWEEN now() AND now() + make_interval(days => %(days)s)
            ORDER BY deadline_at
            """,
            {"days": days_ahead},
        )
        upcoming = cur.fetchall()

    if upcoming:
        lines = [
            f"- Offer #{o['id']} on parcel {o['parcel_id']} ({o['applicant_name']}) "
            f"due {o['deadline_at']}"
            for o in upcoming
        ]
        alert.notify(
            f"{len(upcoming)} offer deadline(s) in the next {days_ahead} days",
            "\n".join(lines),
        )
    logger.info("offer_deadline_reminders: %d upcoming", len(upcoming))
    return len(upcoming)


def inspection_reminders(alert, days_ahead: int = 1) -> int:
    """
    Alerts on scheduled inspections happening within the next `days_ahead`
    days. Returns the count found.
    """
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, parcel_id, inspector_name, scheduled_date
            FROM inspections
            WHERE status = 'scheduled'
              AND scheduled_date BETWEEN now() AND now() + make_interval(days => %(days)s)
            ORDER BY scheduled_date
            """,
            {"days": days_ahead},
        )
        upcoming = cur.fetchall()

    if upcoming:
        lines = [
            f"- Inspection #{i['id']} on parcel {i['parcel_id']} "
            f"({i['inspector_name'] or 'unassigned'}) at {i['scheduled_date']}"
            for i in upcoming
        ]
        alert.notify(
            f"{len(upcoming)} inspection(s) in the next {days_ahead} day(s)",
            "\n".join(lines),
        )
    logger.info("inspection_reminders: %d upcoming", len(upcoming))
    return len(upcoming)


def document_expiration_alerts(alert, days_ahead: int = 7) -> int:
    """
    Alerts on documents (title reports, surveys, etc.) expiring within the
    next `days_ahead` days. Returns the count found.
    """
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, type, filename, parcel_id, offer_id, acquisition_id, expires_at
            FROM documents
            WHERE expires_at IS NOT NULL
              AND expires_at BETWEEN now() AND now() + make_interval(days => %(days)s)
            ORDER BY expires_at
            """,
            {"days": days_ahead},
        )
        expiring = cur.fetchall()

    if expiring:
        lines = [
            f"- {d['type']} '{d['filename']}' (doc #{d['id']}) expires {d['expires_at']}"
            for d in expiring
        ]
        alert.notify(
            f"{len(expiring)} document(s) expiring in the next {days_ahead} days",
            "\n".join(lines),
        )
    logger.info("document_expiration_alerts: %d expiring", len(expiring))
    return len(expiring)


def monthly_report(alert) -> dict:
    """
    Statewide summary for the past month: parcels by status, offers by
    status, dispositions closed. Returns the summary dict (also emailed).
    """
    with get_cursor() as cur:
        cur.execute("SELECT status, count(*) AS n FROM parcels GROUP BY status")
        parcels_by_status = {row["status"]: row["n"] for row in cur.fetchall()}

        cur.execute("SELECT status, count(*) AS n FROM offers GROUP BY status")
        offers_by_status = {row["status"]: row["n"] for row in cur.fetchall()}

        cur.execute(
            """
            SELECT count(*) AS n FROM dispositions
            WHERE status = 'closed' AND closed_at >= date_trunc('month', now())
            """
        )
        closed_this_month = cur.fetchone()["n"]

    summary = {
        "parcels_by_status": parcels_by_status,
        "offers_by_status": offers_by_status,
        "dispositions_closed_this_month": closed_this_month,
    }

    body_lines = ["Parcels by status:"]
    body_lines += [f"  {k}: {v}" for k, v in parcels_by_status.items()]
    body_lines.append("Offers by status:")
    body_lines += [f"  {k}: {v}" for k, v in offers_by_status.items()]
    body_lines.append(f"Dispositions closed this month: {closed_this_month}")

    alert.notify("Monthly Land Bank Report", "\n".join(body_lines))
    logger.info("monthly_report: %s", summary)
    return summary
