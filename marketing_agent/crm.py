"""
CRM state for the Marketing & Outreach Agent: contacts, engagement
events, and county segmentation.

Automatic segmentation is limited to the one real signal available in
this database: whether a county already has parcels on file (i.e. is
already using this platform) versus not (a prospect being pitched). No
firmographic/demographic data source (population, existing land bank
software vendor, etc.) is integrated anywhere in this repo, so this
does NOT claim to segment on those — `segment_by_onboarding_status`
computes only the 'onboarded' / 'prospect' split, joined against the
real `parcels.county` column. Anything more specific is a manual
`segment` value set via upsert_contact(), not an automated guess.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

logger = logging.getLogger(__name__)


@dataclass
class UpsertResult:
    contact_id: int
    created: bool


def upsert_contact(
    get_cursor: Callable,
    county: str,
    contact_email: str,
    contact_name: Optional[str] = None,
    contact_phone: Optional[str] = None,
    segment: Optional[str] = None,
    notes: Optional[str] = None,
) -> UpsertResult:
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO county_outreach_contacts (county, contact_email, contact_name, contact_phone, segment, notes)
            VALUES (%(county)s, %(email)s, %(name)s, %(phone)s, %(segment)s, %(notes)s)
            ON CONFLICT (county, contact_email) DO UPDATE SET
                contact_name = COALESCE(EXCLUDED.contact_name, county_outreach_contacts.contact_name),
                contact_phone = COALESCE(EXCLUDED.contact_phone, county_outreach_contacts.contact_phone),
                segment = COALESCE(EXCLUDED.segment, county_outreach_contacts.segment),
                notes = COALESCE(EXCLUDED.notes, county_outreach_contacts.notes),
                updated_at = now()
            RETURNING id, (xmax = 0) AS inserted
            """,
            {"county": county, "email": contact_email, "name": contact_name,
             "phone": contact_phone, "segment": segment, "notes": notes},
        )
        row = cur.fetchone()
    return UpsertResult(contact_id=row["id"], created=row["inserted"])


def list_contacts(get_cursor: Callable, segment: Optional[str] = None) -> list[dict]:
    query = "SELECT * FROM county_outreach_contacts"
    params = {}
    if segment:
        query += " WHERE segment = %(segment)s"
        params["segment"] = segment
    query += " ORDER BY county"
    with get_cursor() as cur:
        cur.execute(query, params)
        return cur.fetchall()


def log_event(get_cursor: Callable, contact_id: int, event_type: str, detail: Optional[str] = None) -> int:
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO county_outreach_events (contact_id, event_type, detail)
            VALUES (%(contact_id)s, %(event_type)s, %(detail)s)
            RETURNING id
            """,
            {"contact_id": contact_id, "event_type": event_type, "detail": detail},
        )
        return cur.fetchone()["id"]


def engagement_history(get_cursor: Callable, contact_id: int) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            "SELECT * FROM county_outreach_events WHERE contact_id = %(contact_id)s ORDER BY occurred_at DESC",
            {"contact_id": contact_id},
        )
        return cur.fetchall()


def segment_by_onboarding_status(get_cursor: Callable) -> dict[str, list[str]]:
    with get_cursor() as cur:
        cur.execute("SELECT DISTINCT county FROM parcels WHERE county IS NOT NULL")
        onboarded_counties = {row["county"].lower() for row in cur.fetchall()}

        cur.execute("SELECT DISTINCT county FROM county_outreach_contacts")
        contact_counties = [row["county"] for row in cur.fetchall()]

    onboarded = [c for c in contact_counties if c.lower() in onboarded_counties]
    prospect = [c for c in contact_counties if c.lower() not in onboarded_counties]
    logger.info("segment_by_onboarding_status: %d onboarded, %d prospect", len(onboarded), len(prospect))
    return {"onboarded": onboarded, "prospect": prospect}


def stale_contacts(get_cursor: Callable, days: int) -> list[dict]:
    """
    Contacts with no logged event in `days` (or never contacted at all)
    — the real signal driving scheduler.py's automatic follow-up.
    """
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT c.*, MAX(e.occurred_at) AS last_event_at
            FROM county_outreach_contacts c
            LEFT JOIN county_outreach_events e ON e.contact_id = c.id
            GROUP BY c.id
            HAVING MAX(e.occurred_at) IS NULL
                OR MAX(e.occurred_at) < now() - (%(days)s || ' days')::interval
            ORDER BY last_event_at ASC NULLS FIRST
            """,
            {"days": days},
        )
        return cur.fetchall()
