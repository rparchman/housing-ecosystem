"""
Reading per-county configuration, with defaults.

Kept separate from api/routes/settings.py because the workflow routes need to
READ settings without importing a router, and the scheduler needs them
without importing anything from the API's routing layer at all.

The defaults here must stay in step with the column defaults in
db/migrations/0010_county_settings.sql. They're duplicated on purpose: the
DB defaults apply when a row is created, these apply when no row exists, and
a county with no row must behave identically to one with an untouched row.
Any other arrangement means "we haven't configured this county yet" quietly
becomes a different policy from "we configured it and changed nothing".
"""
from typing import Optional

DEFAULTS = {
    "contact_name": None,
    "contact_email": None,
    "contact_phone": None,
    "portal_notice": None,
    "offer_deadline_days": 21,
    "require_score_before_approval": False,
    "enabled_programs": ["side_lot", "standard_sale", "rfp", "demolition"],
    "offer_deadline_reminder_days": 3,
    "inspection_reminder_days": 1,
    "document_expiry_warning_days": 7,
    "alert_email": None,
}

# Columns a client may write. `county` is excluded: renaming a settings row's
# county would silently re-point one county's policy at another's parcels.
EDITABLE_FIELDS = tuple(DEFAULTS.keys())


def load(cur, county: Optional[str]) -> dict:
    """
    Effective settings for a county: the stored row if there is one, the
    defaults if not. Never returns None, so callers never need a null check
    around a policy decision.
    """
    settings = dict(DEFAULTS)
    settings["county"] = county
    settings["configured"] = False

    if not county:
        return settings

    cur.execute(
        f"""
        SELECT county, {', '.join(DEFAULTS)}, updated_by, updated_at
        FROM county_settings
        WHERE lower(county) = lower(%(county)s)
        """,
        {"county": county},
    )
    row = cur.fetchone()
    if row is None:
        return settings

    settings.update({k: v for k, v in row.items() if v is not None or k in DEFAULTS})
    settings["configured"] = True
    return settings
