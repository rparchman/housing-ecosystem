from fastapi import APIRouter

from api.db import get_cursor

router = APIRouter()


@router.get("/counts")
def counts():
    """
    Returns basic statewide analytics:
        - parcels per county
        - land bank availability counts
        - program distribution
    """
    with get_cursor() as cur:
        cur.execute("SELECT county, count(*) AS n FROM parcels GROUP BY county")
        counties = {row["county"]: row["n"] for row in cur.fetchall()}

        cur.execute("SELECT program, count(*) AS n FROM landbank_entries GROUP BY program")
        programs = {row["program"]: row["n"] for row in cur.fetchall()}

        cur.execute("SELECT status, count(*) AS n FROM landbank_entries GROUP BY status")
        statuses = {row["status"]: row["n"] for row in cur.fetchall()}

    return {"counties": counties, "programs": programs, "statuses": statuses}


@router.get("/summary")
def summary():
    """
    Returns high-level statewide summary.
    """
    with get_cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM parcels")
        total_parcels = cur.fetchone()["n"]

        cur.execute("SELECT count(*) AS n FROM landbank_entries")
        total_landbank = cur.fetchone()["n"]

        cur.execute("SELECT count(*) AS n FROM landbank_entries WHERE status = 'available'")
        available = cur.fetchone()["n"]

    coverage_percent = round((total_landbank / total_parcels) * 100, 2) if total_parcels else 0.0

    return {
        "total_parcels": total_parcels,
        "landbank_properties": total_landbank,
        "available_landbank": available,
        "coverage_percent": coverage_percent,
    }
