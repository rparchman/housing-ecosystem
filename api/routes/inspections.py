"""
Inspection scheduling and outcomes.

The `inspections` table and the scheduler's daily reminder job
(scheduler/reminder_jobs.py) both already existed, but nothing could write a
row: the job has been querying a table no code could populate. These routes
close that loop.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.access import assert_parcel_county_access, scope_filter_to_granted_counties
from api.auth import require_role
from api.db import get_cursor
from api import audit

router = APIRouter()

VALID_STATUSES = {"scheduled", "completed", "cancelled", "missed"}

# An inspection that's been carried out is a record of what happened, and
# editing it after the fact undermines its evidentiary value in a code
# enforcement or FOIA context. Findings stay editable only while the
# inspection is still open.
TERMINAL_STATUSES = {"completed", "cancelled"}


class InspectionCreate(BaseModel):
    parcel_id: str
    scheduled_date: datetime
    inspector_name: Optional[str] = Field(None, max_length=200)
    findings: Optional[str] = None


class InspectionUpdate(BaseModel):
    status: Optional[str] = None
    scheduled_date: Optional[datetime] = None
    inspector_name: Optional[str] = Field(None, max_length=200)
    findings: Optional[str] = None


@router.post("", status_code=201)
@router.post("/")
def create_inspection(
    body: InspectionCreate,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    with get_cursor(commit=True) as cur:
        assert_parcel_county_access(cur, body.parcel_id, current_user)

        cur.execute(
            """
            INSERT INTO inspections (parcel_id, scheduled_date, inspector_name, findings, created_by)
            VALUES (%(parcel_id)s, %(scheduled_date)s, %(inspector_name)s, %(findings)s, %(created_by)s)
            RETURNING id, parcel_id, scheduled_date, inspector_name, status, findings, created_at
            """,
            {
                "parcel_id": body.parcel_id,
                "scheduled_date": body.scheduled_date,
                "inspector_name": body.inspector_name,
                "findings": body.findings,
                "created_by": current_user["id"],
            },
        )
        created = cur.fetchone()

    audit.record(
        "create", "inspection", str(created["id"]),
        actor_user_id=current_user["id"], after=dict(created),
    )
    return created


@router.get("")
@router.get("/")
def list_inspections(
    parcel_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None, description=f"One of: {', '.join(sorted(VALID_STATUSES))}"),
    county: Optional[str] = Query(None),
    upcoming_days: Optional[int] = Query(None, ge=1, le=365, description="Only inspections scheduled within N days"),
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    if status and status not in VALID_STATUSES:
        raise HTTPException(400, f"status must be one of {sorted(VALID_STATUSES)}")

    with get_cursor() as cur:
        where = []
        params: dict = {}

        scope_sql, scope_params = scope_filter_to_granted_counties(cur, current_user, county)
        if scope_sql:
            where.append(scope_sql)
            params.update(scope_params or {})

        if parcel_id:
            where.append("i.parcel_id = %(parcel_id)s")
            params["parcel_id"] = parcel_id
        if status:
            where.append("i.status = %(status)s")
            params["status"] = status
        if upcoming_days:
            # make_interval, not string concatenation: `%s || ' days'` fails
            # with "operator does not exist: integer || text" (same trap the
            # scheduler's reminder jobs already hit).
            where.append("i.scheduled_date BETWEEN now() AND now() + make_interval(days => %(days)s)")
            params["days"] = upcoming_days

        where_clause = f"WHERE {' AND '.join(where)}" if where else ""
        cur.execute(
            f"""
            SELECT i.id, i.parcel_id, p.address, p.county, i.scheduled_date,
                   i.inspector_name, i.status, i.findings, i.created_at
            FROM inspections i
            JOIN parcels p ON p.id = i.parcel_id
            {where_clause}
            ORDER BY i.scheduled_date DESC
            LIMIT 500
            """,
            params,
        )
        results = cur.fetchall()

    return {"count": len(results), "results": results}


@router.patch("/{inspection_id}")
def update_inspection(
    inspection_id: int,
    body: InspectionUpdate,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    if body.status and body.status not in VALID_STATUSES:
        raise HTTPException(400, f"status must be one of {sorted(VALID_STATUSES)}")

    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            SELECT id, parcel_id, scheduled_date, inspector_name, status, findings
            FROM inspections WHERE id = %(id)s
            """,
            {"id": inspection_id},
        )
        existing = cur.fetchone()
        if existing is None:
            raise HTTPException(404, "Inspection not found")

        assert_parcel_county_access(cur, existing["parcel_id"], current_user)

        if existing["status"] in TERMINAL_STATUSES:
            raise HTTPException(
                409,
                f"Inspection is already {existing['status']} and can no longer be edited. "
                "Schedule a new inspection instead.",
            )

        # Only overwrite fields the caller actually sent, so a PATCH that
        # sets status doesn't blank out findings.
        changes = body.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(400, "No fields to update")

        allowed = {"status", "scheduled_date", "inspector_name", "findings"}
        assignments = ", ".join(f"{k} = %({k})s" for k in changes if k in allowed)
        if not assignments:
            raise HTTPException(400, "No updatable fields provided")

        cur.execute(
            f"""
            UPDATE inspections SET {assignments}
            WHERE id = %(id)s
            RETURNING id, parcel_id, scheduled_date, inspector_name, status, findings, created_at
            """,
            {**changes, "id": inspection_id},
        )
        updated = cur.fetchone()

    audit.record(
        "update", "inspection", str(inspection_id),
        actor_user_id=current_user["id"], before=dict(existing), after=dict(updated),
    )
    return updated
