from fastapi import APIRouter

from api.db import get_cursor
from api.routes.parcels import PARCEL_SELECT

router = APIRouter()


@router.get("")
@router.get("/")
def search(q: str):
    """
    Searches parcels by id, address, owner, or land bank program/status.
    """
    like = f"%{q}%"
    with get_cursor() as cur:
        cur.execute(
            f"""
            {PARCEL_SELECT}
            WHERE p.id ILIKE %(q)s
               OR p.address ILIKE %(q)s
               OR o.name ILIKE %(q)s
               OR l.program ILIKE %(q)s
               OR l.status ILIKE %(q)s
            ORDER BY p.id
            LIMIT 100
            """,
            {"q": like},
        )
        results = cur.fetchall()

    return {"count": len(results), "results": results}
