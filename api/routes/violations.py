"""
Code violation tracking against a parcel.

Violations are open-or-resolved only (violation_status enum,
db/migrations/0002). Resolving one stamps resolved_date; reopening clears it,
so the pair can never contradict each other.
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.access import assert_parcel_county_access, scope_filter_to_granted_counties
from api.auth import require_role
from api.db import get_cursor
from api import audit

router = APIRouter()

VALID_STATUSES = {"open", "resolved"}


class ViolationCreate(BaseModel):
    parcel_id: str
    code: Optional[str] = Field(None, max_length=100, description="Ordinance/code reference, e.g. PM-304.14")
    description: Optional[str] = None
    reported_date: Optional[date] = None


class ViolationUpdate(BaseModel):
    status: Optional[str] = None
    code: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None


@router.post("", status_code=201)
@router.post("/")
def create_violation(
    body: ViolationCreate,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    with get_cursor(commit=True) as cur:
        assert_parcel_county_access(cur, body.parcel_id, current_user)

        cur.execute(
            """
            INSERT INTO violations (parcel_id, code, description, reported_date)
            VALUES (
                %(parcel_id)s, %(code)s, %(description)s,
                COALESCE(%(reported_date)s, CURRENT_DATE)
            )
            RETURNING id, parcel_id, code, description, status, reported_date, resolved_date
            """,
            {
                "parcel_id": body.parcel_id,
                "code": body.code,
                "description": body.description,
                "reported_date": body.reported_date,
            },
        )
        created = cur.fetchone()

    audit.record(
        "create", "violation", str(created["id"]),
        actor_user_id=current_user["id"], after=dict(created),
    )
    return created


@router.get("")
@router.get("/")
def list_violations(
    parcel_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None, description="open | resolved"),
    county: Optional[str] = Query(None),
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
            where.append("v.parcel_id = %(parcel_id)s")
            params["parcel_id"] = parcel_id
        if status:
            where.append("v.status = %(status)s")
            params["status"] = status

        where_clause = f"WHERE {' AND '.join(where)}" if where else ""
        cur.execute(
            f"""
            SELECT v.id, v.parcel_id, p.address, p.county, v.code, v.description,
                   v.status, v.reported_date, v.resolved_date
            FROM violations v
            JOIN parcels p ON p.id = v.parcel_id
            {where_clause}
            ORDER BY (v.status = 'open') DESC, v.reported_date DESC
            LIMIT 500
            """,
            params,
        )
        results = cur.fetchall()

    return {"count": len(results), "results": results}


@router.patch("/{violation_id}")
def update_violation(
    violation_id: int,
    body: ViolationUpdate,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    if body.status and body.status not in VALID_STATUSES:
        raise HTTPException(400, f"status must be one of {sorted(VALID_STATUSES)}")

    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "No fields to update")

    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            SELECT id, parcel_id, code, description, status, reported_date, resolved_date
            FROM violations WHERE id = %(id)s
            """,
            {"id": violation_id},
        )
        existing = cur.fetchone()
        if existing is None:
            raise HTTPException(404, "Violation not found")

        assert_parcel_county_access(cur, existing["parcel_id"], current_user)

        assignments = [f"{k} = %({k})s" for k in changes if k in {"status", "code", "description"}]
        if not assignments:
            raise HTTPException(400, "No updatable fields provided")

        # Keep status and resolved_date consistent as a pair. Setting one
        # without the other is how you end up with resolved violations that
        # have no resolution date, or open ones that claim to be resolved.
        if changes.get("status") == "resolved":
            assignments.append("resolved_date = COALESCE(resolved_date, CURRENT_DATE)")
        elif changes.get("status") == "open":
            assignments.append("resolved_date = NULL")

        cur.execute(
            f"""
            UPDATE violations SET {', '.join(assignments)}
            WHERE id = %(id)s
            RETURNING id, parcel_id, code, description, status, reported_date, resolved_date
            """,
            {**changes, "id": violation_id},
        )
        updated = cur.fetchone()

    audit.record(
        "update", "violation", str(violation_id),
        actor_user_id=current_user["id"], before=dict(existing), after=dict(updated),
    )
    return updated
