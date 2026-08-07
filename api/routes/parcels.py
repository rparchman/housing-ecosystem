from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Optional

from pydantic import BaseModel, Field

from api.access import assert_parcel_county_access
from api.auth import require_role
from api.db import get_cursor
from api import audit

router = APIRouter()

# db/migrations/0002_full_schema.sql, parcel_status enum.
PARCEL_STATUSES = {
    "available", "under_review", "pending_sale", "sold",
    "demolition_candidate", "rehab_candidate", "side_lot_eligible",
}

# Statuses the disposition workflow owns. Letting staff hand-edit these from
# the inventory screen would let a parcel be marked 'sold' with no approved
# offer and no audit trail of who bought it - the workflow endpoints exist
# precisely so that transition is accompanied by a record.
WORKFLOW_OWNED_STATUSES = {"pending_sale", "sold"}

# Allow-listed sort options mapped to safe ORDER BY clauses. This is
# deliberately a lookup table rather than interpolating a client-supplied
# column/direction string into SQL — that would be a straightforward SQL
# injection vector on a public, unauthenticated endpoint.
SORT_OPTIONS = {
    "price_asc": "p.assessed_value ASC NULLS LAST",
    "price_desc": "p.assessed_value DESC NULLS LAST",
    "county_asc": "p.county ASC, p.id ASC",
    "address_asc": "p.address ASC",
}
DEFAULT_SORT = "p.id ASC"

PARCEL_JOINS = """
    FROM parcels p
    LEFT JOIN owners o ON o.id = p.owner_id
    LEFT JOIN landbank_entries l ON l.parcel_id = p.id
"""

PARCEL_SELECT = f"""
    SELECT
        p.id AS parcel_id,
        p.county,
        p.address,
        p.zip,
        o.name AS owner,
        p.zoning_code,
        p.area_sqft,
        p.assessed_value,
        p.tax_status,
        ST_AsGeoJSON(p.geom)::json AS geometry,
        -- A guaranteed Point for map pins, whatever `geom` happens to be.
        -- parcels.geom is geometry(Geometry,4326) and holds a mix: scraped
        -- land bank rows are centroids, GIS-backfilled rows (db/backfill_gis.py)
        -- are real polygons. A client that indexed coordinates[0]/[1] directly
        -- worked for one and broke silently on the other.
        --
        -- PointOnSurface, not Centroid: the centroid of an L-shaped or
        -- horseshoe parcel can land outside the parcel, dropping the pin in
        -- next door's yard. PointOnSurface is guaranteed to sit on the shape.
        ST_AsGeoJSON(ST_PointOnSurface(p.geom))::json AS centroid,
        CASE WHEN l.parcel_id IS NULL THEN NULL
             ELSE json_build_object('program', l.program, 'status', l.status, 'photo_url', l.photo_url, 'listing_url', l.listing_url)
        END AS landbank
    {PARCEL_JOINS}
"""


def _parcel_filters(
    county=None, zip_code=None, zoning_code=None, program=None, landbank_status=None,
    min_area=None, max_area=None, min_cost=None, max_cost=None,
) -> tuple[str, dict]:
    """
    Builds the shared WHERE clause + params for the parcel list endpoints.

    Extracted so /parcels and /parcels/map-points filter identically — if
    they drift, the map silently stops agreeing with the table below it,
    which is worse than either being wrong on its own.
    """
    where = []
    params: dict = {}

    if county:
        where.append("lower(p.county) = lower(%(county)s)")
        params["county"] = county
    if zip_code:
        where.append("p.zip = %(zip)s")
        params["zip"] = zip_code
    if zoning_code:
        where.append("upper(p.zoning_code) = upper(%(zoning_code)s)")
        params["zoning_code"] = zoning_code
    if program:
        where.append("lower(l.program) = lower(%(program)s)")
        params["program"] = program
    if landbank_status:
        where.append("lower(l.status) = lower(%(landbank_status)s)")
        params["landbank_status"] = landbank_status
    if min_area is not None:
        where.append("p.area_sqft >= %(min_area)s")
        params["min_area"] = min_area
    if max_area is not None:
        where.append("p.area_sqft <= %(max_area)s")
        params["max_area"] = max_area
    if min_cost is not None:
        where.append("p.assessed_value >= %(min_cost)s")
        params["min_cost"] = min_cost
    if max_cost is not None:
        where.append("p.assessed_value <= %(max_cost)s")
        params["max_cost"] = max_cost

    return (f"WHERE {' AND '.join(where)}" if where else ""), params


@router.get("")
@router.get("/")
def list_parcels(
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=200),
    county: Optional[str] = Query(None),
    zip_code: Optional[str] = Query(None, alias="zip", description="Filter by postal/ZIP code"),
    zoning_code: Optional[str] = Query(None),
    program: Optional[str] = Query(None, description="Land bank program/description, e.g. auction, demo, rehab"),
    landbank_status: Optional[str] = Query(None, description="Land bank disposition status, e.g. available, pending, sold"),
    min_area: Optional[float] = Query(None),
    max_area: Optional[float] = Query(None),
    min_cost: Optional[float] = Query(None, description="Minimum assessed value"),
    max_cost: Optional[float] = Query(None, description="Maximum assessed value"),
    sort: Optional[str] = Query(
        None, description=f"One of: {', '.join(SORT_OPTIONS)}. Defaults to parcel ID order."
    ),
):
    """
    Returns a paginated, filterable list of parcels.
    """
    where_clause, params = _parcel_filters(
        county, zip_code, zoning_code, program, landbank_status,
        min_area, max_area, min_cost, max_cost,
    )
    order_clause = SORT_OPTIONS.get(sort, DEFAULT_SORT)
    offset = (page - 1) * limit

    with get_cursor() as cur:
        # The count query joins landbank_entries too (not just parcels) since
        # the `program` filter above references l.program — omitting the
        # join here would make that filter fail with an undefined-alias error
        # whenever `program` is passed.
        cur.execute(f"SELECT count(*) AS total {PARCEL_JOINS} {where_clause}", params)
        total = cur.fetchone()["total"]

        cur.execute(
            f"{PARCEL_SELECT} {where_clause} ORDER BY {order_clause} LIMIT %(limit)s OFFSET %(offset)s",
            {**params, "limit": limit, "offset": offset},
        )
        results = cur.fetchall()

    return {"total": total, "page": page, "limit": limit, "results": results}


@router.get("/map-points")
def list_map_points(
    limit: int = Query(5000, ge=1, le=25000),
    county: Optional[str] = Query(None),
    zip_code: Optional[str] = Query(None, alias="zip"),
    zoning_code: Optional[str] = Query(None),
    program: Optional[str] = Query(None),
    landbank_status: Optional[str] = Query(None),
    min_area: Optional[float] = Query(None),
    max_area: Optional[float] = Query(None),
    min_cost: Optional[float] = Query(None),
    max_cost: Optional[float] = Query(None),
):
    """
    Every parcel matching the filters, for map rendering — unpaginated.

    /parcels caps `limit` at 200 because it backs a paginated table, which
    meant the map beside that table only ever plotted the current page: 100
    pins out of thousands, on the screen that's supposed to demonstrate
    statewide coverage. This endpoint exists so the map can show the whole
    filtered set at once (the frontend clusters them), while the table keeps
    paginating independently.

    Filters are shared with /parcels via _parcel_filters(), so the two can't
    disagree. Rows with no geometry are excluded — they'd be unplottable and
    would only inflate the payload.

    The cap is a safety valve, not a page size: at ~4k parcels statewide
    today the default 5000 returns everything. If a future dataset exceeds
    it the map silently truncates, which is the point at which this should
    become a viewport (bbox/ST_Intersects) query instead — see
    docs/architecture.md §3.4.
    """
    where_clause, params = _parcel_filters(
        county, zip_code, zoning_code, program, landbank_status,
        min_area, max_area, min_cost, max_cost,
    )
    geom_filter = "p.geom IS NOT NULL"
    where_clause = f"{where_clause} AND {geom_filter}" if where_clause else f"WHERE {geom_filter}"

    with get_cursor() as cur:
        cur.execute(
            f"{PARCEL_SELECT} {where_clause} ORDER BY p.id LIMIT %(limit)s",
            {**params, "limit": limit},
        )
        results = cur.fetchall()

    return {"count": len(results), "truncated": len(results) >= limit, "results": results}


@router.get("/counties")
def list_counties():
    """
    Distinct counties currently in the parcels table — drives the county
    filter dropdown on the frontend instead of a free-text field, so it
    only ever offers counties that actually have data.
    """
    with get_cursor() as cur:
        cur.execute("SELECT DISTINCT county FROM parcels WHERE county IS NOT NULL ORDER BY county")
        rows = cur.fetchall()
    return {"counties": [row["county"] for row in rows]}


@router.get("/programs")
def list_programs():
    """
    Distinct land bank program/description values currently in use (e.g.
    auction, demo, rehab, foreclosure, side_lot) — drives the program filter
    dropdown on the frontend instead of hardcoding a fixed list, so new
    program values introduced by future ingestion show up automatically.
    """
    with get_cursor() as cur:
        cur.execute(
            "SELECT DISTINCT program FROM landbank_entries WHERE program IS NOT NULL ORDER BY program"
        )
        rows = cur.fetchall()
    return {"programs": [row["program"] for row in rows]}


@router.get("/zoning-codes")
def list_zoning_codes():
    """
    Distinct zoning codes currently in use — same pattern as list_counties/
    list_programs/list_landbank_statuses above, drives the new Advanced
    Filters zoning dropdown (docs/modern-ui-specification.md section 5).
    Zoning filtering itself (`zoning_code` param on list_parcels) already
    existed; this just exposes the option list.
    """
    with get_cursor() as cur:
        cur.execute(
            "SELECT DISTINCT zoning_code FROM parcels WHERE zoning_code IS NOT NULL ORDER BY zoning_code"
        )
        rows = cur.fetchall()
    return {"zoning_codes": [row["zoning_code"] for row in rows]}


@router.get("/landbank-statuses")
def list_landbank_statuses():
    """
    Distinct land bank disposition status values currently in use — same
    pattern as list_programs above, drives the new Advanced Filters land
    bank status dropdown (docs/modern-ui-specification.md section 5).
    """
    with get_cursor() as cur:
        cur.execute(
            "SELECT DISTINCT status FROM landbank_entries WHERE status IS NOT NULL ORDER BY status"
        )
        rows = cur.fetchall()
    return {"statuses": [row["status"] for row in rows]}


@router.get("/{parcel_id}")
def get_parcel(parcel_id: str):
    """
    Returns unified parcel data + land bank enrichment.
    """
    with get_cursor() as cur:
        cur.execute(f"{PARCEL_SELECT} WHERE p.id = %(parcel_id)s", {"parcel_id": parcel_id.upper()})
        record = cur.fetchone()

    if record is None:
        raise HTTPException(404, "Parcel not found")
    return record


class ParcelUpdate(BaseModel):
    """
    Inventory corrections. Deliberately narrow.

    id and county are absent: changing a parcel's id would orphan every
    offer, inspection and document pointing at it, and changing its county
    would move it between tenants, which is a county-isolation bypass wearing
    an edit form. Both are re-imports, not edits.

    geom is absent too - boundaries come from GIS (db/backfill_gis.py), not
    from someone typing coordinates.
    """
    status: Optional[str] = None
    address: Optional[str] = Field(None, max_length=300)
    zip: Optional[str] = Field(None, max_length=10)
    zoning_code: Optional[str] = Field(None, max_length=50)
    area_sqft: Optional[float] = Field(None, ge=0)
    assessed_value: Optional[float] = Field(None, ge=0)


@router.patch("/{parcel_id}")
def update_parcel(
    parcel_id: str,
    body: ParcelUpdate,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    """
    Correct a parcel record.

    Exists because until now the ONLY way a parcel's status could change was
    as a side effect of the offer workflow. Real inventory work needs more
    than that: a parcel gets flagged as a demolition candidate after an
    inspection, a zoning code arrives from the assessor, an address is
    recorded wrong at the source. Without this, those corrections had to be
    made directly in the database, which is both unauditable and exactly the
    access a land bank's IT reviewer will ask about.
    """
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "No fields to update")

    if "status" in changes:
        status = changes["status"]
        if status not in PARCEL_STATUSES:
            raise HTTPException(400, f"status must be one of {sorted(PARCEL_STATUSES)}")
        if status in WORKFLOW_OWNED_STATUSES:
            raise HTTPException(
                409,
                f"'{status}' is set by the disposition workflow, not by editing. "
                "Use the offer approve/close endpoints so the sale is recorded.",
            )

    if "zoning_code" in changes and changes["zoning_code"]:
        changes["zoning_code"] = changes["zoning_code"].upper()

    with get_cursor(commit=True) as cur:
        assert_parcel_county_access(cur, parcel_id, current_user)

        cur.execute(
            """
            SELECT id, county, address, zip, zoning_code, area_sqft,
                   assessed_value, status::text AS status
            FROM parcels WHERE id = %(id)s
            """,
            {"id": parcel_id},
        )
        before = cur.fetchone()

        # A parcel already sold shouldn't be quietly re-edited; its record is
        # part of a closed transaction.
        if before["status"] == "sold" and "status" in changes:
            raise HTTPException(409, "This parcel is sold; its status can no longer be changed.")

        # zoning_code is an FK to zoning_codes. Insert unknown codes rather
        # than rejecting the edit: county assessors introduce codes we've
        # never seen, and blocking staff on a missing lookup row helps nobody.
        if changes.get("zoning_code"):
            cur.execute(
                "INSERT INTO zoning_codes (code) VALUES (%(code)s) ON CONFLICT DO NOTHING",
                {"code": changes["zoning_code"]},
            )

        assignments = ", ".join(f"{field} = %({field})s" for field in changes)
        cur.execute(
            f"""
            UPDATE parcels SET {assignments}, updated_at = now()
            WHERE id = %(id)s
            RETURNING id, county, address, zip, zoning_code, area_sqft,
                      assessed_value, status::text AS status, updated_at
            """,
            {**changes, "id": parcel_id},
        )
        after = cur.fetchone()

    audit.record(
        "update", "parcel", parcel_id,
        actor_user_id=current_user["id"], before=dict(before), after=dict(after),
    )
    return after


@router.get("/county/{county}")
def get_parcels_by_county(county: str):
    """
    Returns all parcels for a given county.
    """
    with get_cursor() as cur:
        cur.execute(f"{PARCEL_SELECT} WHERE lower(p.county) = lower(%(county)s)", {"county": county})
        results = cur.fetchall()

    return {"count": len(results), "results": results}
