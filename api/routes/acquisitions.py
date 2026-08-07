from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.auth import require_role
from api.db import get_cursor
from api import audit

router = APIRouter()


class AcquireRequest(BaseModel):
    source: str  # tax_foreclosure | donation | purchase
    acquired_date: date
    cost: Optional[float] = None
    notes: Optional[str] = None


class AcquisitionOut(BaseModel):
    id: int
    parcel_id: str
    source: str
    acquired_date: date
    cost: Optional[float]
    notes: Optional[str]


@router.post("/{parcel_id}/acquire", response_model=AcquisitionOut, status_code=201)
def acquire_parcel(
    parcel_id: str,
    body: AcquireRequest,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    """
    Records how/when the land bank acquired a parcel. Does not change the
    parcel's disposition status — a freshly acquired parcel starts in
    'under_review' until staff clears it for a program (side-lot, sale, etc).
    """
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT id FROM parcels WHERE id = %(id)s", {"id": parcel_id})
        if cur.fetchone() is None:
            raise HTTPException(404, "Parcel not found")

        cur.execute(
            """
            INSERT INTO acquisitions (parcel_id, source, acquired_date, cost, notes, created_by)
            VALUES (%(parcel_id)s, %(source)s, %(acquired_date)s, %(cost)s, %(notes)s, %(created_by)s)
            RETURNING id, parcel_id, source, acquired_date, cost, notes
            """,
            {
                "parcel_id": parcel_id,
                "source": body.source,
                "acquired_date": body.acquired_date,
                "cost": body.cost,
                "notes": body.notes,
                "created_by": current_user["id"],
            },
        )
        acquisition = cur.fetchone()

        cur.execute(
            "UPDATE parcels SET status = 'under_review', updated_at = now() WHERE id = %(id)s",
            {"id": parcel_id},
        )

    audit.record(
        "create", "acquisition", str(acquisition["id"]),
        actor_user_id=current_user["id"], after=dict(acquisition),
    )

    return acquisition
