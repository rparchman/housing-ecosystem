"""
Per-county settings administration.

Read by staff, written by directors and admins. That split is deliberate:
these values change policy, not data. Raising offer_deadline_days changes
every future applicant's window; turning off require_score_before_approval
removes a control on how public assets get disposed of. Those are decisions
someone signs for, and every write here is audit-logged with before/after.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field

from api.auth import require_role, user_granted_counties
from api.county_settings import DEFAULTS, load
from api.db import get_cursor
from api import audit

router = APIRouter()

VALID_PROGRAMS = {"side_lot", "standard_sale", "rfp", "demolition"}


class SettingsUpdate(BaseModel):
    contact_name: Optional[str] = Field(None, max_length=200)
    contact_email: Optional[EmailStr] = None
    contact_phone: Optional[str] = Field(None, max_length=40)
    portal_notice: Optional[str] = Field(None, max_length=2000)

    offer_deadline_days: Optional[int] = Field(None, ge=1, le=365)
    require_score_before_approval: Optional[bool] = None
    enabled_programs: Optional[List[str]] = None

    offer_deadline_reminder_days: Optional[int] = Field(None, ge=1, le=90)
    inspection_reminder_days: Optional[int] = Field(None, ge=1, le=90)
    document_expiry_warning_days: Optional[int] = Field(None, ge=1, le=365)
    alert_email: Optional[EmailStr] = None


def _assert_county_access(cur, county: str, current_user: dict) -> None:
    if current_user["role"] == "admin":
        return
    cur.execute(
        """
        SELECT 1 FROM user_county_access
        WHERE user_id = %(user_id)s AND lower(county) = lower(%(county)s)
        """,
        {"user_id": current_user["id"], "county": county},
    )
    if cur.fetchone() is None:
        raise HTTPException(403, f"You don't have county rights for '{county}'")


@router.get("/{county}")
def get_settings(
    county: str,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    """
    Effective settings for a county.

    Returns defaults with `configured: false` when no row exists, rather than
    404. A county that has never been configured still HAS effective policy -
    the defaults - and telling the caller "not found" invites them to treat
    the absence as an error and invent their own fallback.
    """
    with get_cursor() as cur:
        _assert_county_access(cur, county, current_user)
        return load(cur, county)


@router.get("")
@router.get("/")
def list_settings(
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    """Effective settings for every county this user can administer."""
    with get_cursor() as cur:
        if current_user["role"] == "admin":
            cur.execute("SELECT DISTINCT county FROM parcels WHERE county IS NOT NULL ORDER BY county")
            counties = [r["county"] for r in cur.fetchall()]
        else:
            counties = user_granted_counties(current_user["id"])

        return {"count": len(counties), "results": [load(cur, c) for c in counties]}


@router.put("/{county}")
def update_settings(
    county: str,
    body: SettingsUpdate,
    current_user: dict = Depends(require_role("director", "admin")),
):
    """
    Create or update a county's settings.

    Upsert rather than separate POST/PUT: from the caller's point of view a
    county always has settings, so "create" versus "update" is an
    implementation detail of whether a row happens to exist yet.
    """
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "No fields to update")

    if "enabled_programs" in changes:
        programs = changes["enabled_programs"] or []
        invalid = set(programs) - VALID_PROGRAMS
        if invalid:
            raise HTTPException(400, f"Unknown programs: {sorted(invalid)}. Valid: {sorted(VALID_PROGRAMS)}")
        if not programs:
            # An empty list would leave applicants with nothing to apply for
            # while the portal still appears to work. Almost certainly a
            # mistake, and a confusing one to diagnose from the outside.
            raise HTTPException(400, "At least one program must remain enabled.")

    with get_cursor(commit=True) as cur:
        _assert_county_access(cur, county, current_user)
        before = load(cur, county)

        columns = ["county"] + list(changes)
        placeholders = ", ".join(f"%({c})s" for c in columns)
        updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in changes)

        cur.execute(
            f"""
            INSERT INTO county_settings ({', '.join(columns)}, updated_by, updated_at)
            VALUES ({placeholders}, %(updated_by)s, now())
            ON CONFLICT (county) DO UPDATE SET
                {updates},
                updated_by = EXCLUDED.updated_by,
                updated_at = now()
            RETURNING county, {', '.join(DEFAULTS)}, updated_by, updated_at
            """,
            {**changes, "county": county, "updated_by": current_user["id"]},
        )
        after = dict(cur.fetchone())

    audit.record(
        "update", "county_settings", county,
        actor_user_id=current_user["id"],
        before={k: v for k, v in before.items() if k in DEFAULTS},
        after={k: v for k, v in after.items() if k in DEFAULTS},
    )

    # Same shape as GET. Returning the bare DB row instead would omit
    # `configured`, so a client that re-renders from the write response would
    # show the county as unconfigured the instant after configuring it. A
    # write should answer the same question a read does.
    after["configured"] = True
    return after
