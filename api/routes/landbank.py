from fastapi import APIRouter

from api.db import get_cursor
from api.routes.parcels import PARCEL_SELECT

router = APIRouter()


@router.get("/available")
def available_properties():
    """
    Returns all land bank properties currently available.
    """
    with get_cursor() as cur:
        cur.execute(f"{PARCEL_SELECT} WHERE l.status = 'available'")
        results = cur.fetchall()
    return {"count": len(results), "results": results}


@router.get("/program/{program}")
def get_by_program(program: str):
    """
    Returns land bank properties by program type (demo, rehab, auction, etc.)
    """
    with get_cursor() as cur:
        cur.execute(
            f"{PARCEL_SELECT} WHERE lower(l.program) = lower(%(program)s)",
            {"program": program},
        )
        results = cur.fetchall()
    return {"count": len(results), "results": results}
