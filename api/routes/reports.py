"""
Operational reports for land bank staff and directors.

These are the numbers a land bank actually has to produce: what do we own,
where is it in the pipeline, what happened last month, what have we been
sitting on too long, and what is out of compliance. Boards ask for the first,
HUD and municipal funders ask for the third, and the last two are how staff
decide what to work on.

Every report is county-scoped through the same helper the rest of the API
uses, so a Wayne director's "inventory report" is Wayne's inventory and not
the state's. A reporting endpoint that quietly aggregates across tenants is a
subtle and serious leak: it discloses another county's holdings and finances
without ever showing a single row that obviously belongs to them.

Read-only. Nothing here writes, so nothing here is audit-logged.
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query

from api.access import scope_filter_to_granted_counties
from api.auth import require_role
from api.db import get_cursor

router = APIRouter()
logger = logging.getLogger(__name__)

# Staff can read reports; nothing here is director-only. Withholding
# aggregate counts from the people doing the work makes the tool worse
# without making it safer - they can already see every underlying row.
READ_ROLES = ("staff", "director", "admin")


def _scoped(cur, current_user, county, extra_where=None):
    """Builds a WHERE clause combining county scoping with report filters."""
    where, params = [], {}

    scope_sql, scope_params = scope_filter_to_granted_counties(cur, current_user, county)
    if scope_sql:
        where.append(scope_sql)
        params.update(scope_params or {})

    for clause, clause_params in (extra_where or []):
        where.append(clause)
        params.update(clause_params or {})

    return (f"WHERE {' AND '.join(where)}" if where else ""), params


@router.get("/inventory")
def inventory_report(
    county: Optional[str] = Query(None),
    current_user: dict = Depends(require_role(*READ_ROLES)),
):
    """
    What we hold, broken down by county, lifecycle status and program.

    Includes assessed value because "how many parcels" and "how much value"
    are different board questions and the second is usually the one that gets
    asked second.
    """
    with get_cursor() as cur:
        where_clause, params = _scoped(cur, current_user, county)

        cur.execute(
            f"""
            SELECT p.county,
                   p.status::text AS status,
                   COUNT(*)                              AS parcels,
                   COALESCE(SUM(p.assessed_value), 0)    AS assessed_value,
                   COALESCE(SUM(p.area_sqft), 0)         AS total_area_sqft,
                   COUNT(*) FILTER (WHERE p.geom IS NOT NULL
                                      AND ST_GeometryType(p.geom) <> 'ST_Point') AS with_boundary
            FROM parcels p
            {where_clause}
            GROUP BY p.county, p.status
            ORDER BY p.county, p.status
            """,
            params,
        )
        by_status = cur.fetchall()

        cur.execute(
            f"""
            SELECT p.county,
                   COALESCE(l.program, 'unassigned') AS program,
                   COALESCE(l.status, 'unknown')     AS landbank_status,
                   COUNT(*) AS parcels
            FROM parcels p
            LEFT JOIN landbank_entries l ON l.parcel_id = p.id
            {where_clause}
            GROUP BY p.county, l.program, l.status
            ORDER BY p.county, parcels DESC
            """,
            params,
        )
        by_program = cur.fetchall()

        cur.execute(
            f"""
            SELECT COUNT(*)                           AS total_parcels,
                   COUNT(DISTINCT p.county)           AS counties,
                   COALESCE(SUM(p.assessed_value), 0) AS assessed_value,
                   -- Data-completeness counters. A land bank evaluating this
                   -- tool should be able to see how much of the record is
                   -- actually populated rather than discovering the gaps
                   -- one blank detail page at a time.
                   COUNT(*) FILTER (WHERE p.zoning_code IS NULL)   AS missing_zoning,
                   COUNT(*) FILTER (WHERE p.area_sqft IS NULL)     AS missing_area,
                   COUNT(*) FILTER (WHERE p.owner_id IS NULL)      AS missing_owner
            FROM parcels p
            {where_clause}
            """,
            params,
        )
        totals = cur.fetchone()

    return {"totals": totals, "by_status": by_status, "by_program": by_program}


@router.get("/pipeline")
def disposition_pipeline(
    county: Optional[str] = Query(None),
    current_user: dict = Depends(require_role(*READ_ROLES)),
):
    """
    The disposition funnel: offers by status and dispositions by type/status,
    plus how long decisions are taking.

    Median time-to-decision is the number that tells a director whether the
    queue is healthy. An average is easily dragged by one offer that sat for
    a year, which is exactly the case a director wants to see separately
    rather than smeared across the metric.
    """
    with get_cursor() as cur:
        where_clause, params = _scoped(cur, current_user, county)

        cur.execute(
            f"""
            SELECT o.status::text AS status,
                   COUNT(*)                            AS offers,
                   COALESCE(SUM(o.offer_amount), 0)    AS total_amount
            FROM offers o
            JOIN parcels p ON p.id = o.parcel_id
            {where_clause}
            GROUP BY o.status
            ORDER BY offers DESC
            """,
            params,
        )
        offers_by_status = cur.fetchall()

        cur.execute(
            f"""
            SELECT d.type::text   AS program,
                   d.status::text AS status,
                   COUNT(*)       AS dispositions
            FROM dispositions d
            JOIN parcels p ON p.id = d.parcel_id
            {where_clause}
            GROUP BY d.type, d.status
            ORDER BY d.type, d.status
            """,
            params,
        )
        dispositions = cur.fetchall()

        cur.execute(
            f"""
            SELECT COUNT(*) AS decided_offers,
                   ROUND(AVG(EXTRACT(EPOCH FROM (o.decided_at - o.submitted_at)) / 86400)::numeric, 1) AS avg_days_to_decision,
                   ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (
                       ORDER BY EXTRACT(EPOCH FROM (o.decided_at - o.submitted_at)) / 86400
                   )::numeric, 1) AS median_days_to_decision
            FROM offers o
            JOIN parcels p ON p.id = o.parcel_id
            {where_clause}
              {'AND' if where_clause else 'WHERE'} o.decided_at IS NOT NULL
            """,
            params,
        )
        timing = cur.fetchone()

        # Offers sitting undecided past their own deadline. This is the
        # actionable list, not a statistic - each row is someone waiting.
        cur.execute(
            f"""
            SELECT o.id, o.parcel_id, p.address, p.county, o.applicant_name,
                   o.offer_amount, o.deadline_at, o.submitted_at,
                   EXTRACT(DAY FROM (now() - o.deadline_at))::int AS days_overdue
            FROM offers o
            JOIN parcels p ON p.id = o.parcel_id
            {where_clause}
              {'AND' if where_clause else 'WHERE'} o.status IN ('submitted', 'under_review', 'scored')
              AND o.deadline_at IS NOT NULL
              AND o.deadline_at < now()
            ORDER BY o.deadline_at
            LIMIT 100
            """,
            params,
        )
        overdue = cur.fetchall()

    return {
        "offers_by_status": offers_by_status,
        "dispositions": dispositions,
        "decision_timing": timing,
        "overdue_offers": {"count": len(overdue), "results": overdue},
    }


@router.get("/activity")
def activity_report(
    days: int = Query(30, ge=1, le=365),
    county: Optional[str] = Query(None),
    current_user: dict = Depends(require_role(*READ_ROLES)),
):
    """
    What happened in the last N days: acquisitions, offers, approvals,
    closings. This is the shape of a monthly board report.
    """
    with get_cursor() as cur:
        where_clause, params = _scoped(cur, current_user, county)
        params["days"] = days
        # make_interval rather than string-concatenated SQL: `%s || ' days'`
        # raises "operator does not exist: integer || text".
        window = "now() - make_interval(days => %(days)s)"
        joiner = "AND" if where_clause else "WHERE"

        cur.execute(
            f"""
            SELECT COUNT(*) AS acquisitions, COALESCE(SUM(a.cost), 0) AS total_cost
            FROM acquisitions a
            JOIN parcels p ON p.id = a.parcel_id
            {where_clause} {joiner} a.acquired_date >= ({window})::date
            """,
            params,
        )
        acquisitions = cur.fetchone()

        cur.execute(
            f"""
            SELECT
                COUNT(*) FILTER (WHERE o.submitted_at >= {window})                              AS offers_received,
                COUNT(*) FILTER (WHERE o.decided_at >= {window} AND o.status = 'approved')      AS offers_approved,
                COUNT(*) FILTER (WHERE o.decided_at >= {window} AND o.status = 'rejected')      AS offers_rejected,
                COALESCE(SUM(o.offer_amount) FILTER (
                    WHERE o.decided_at >= {window} AND o.status = 'approved'), 0)               AS approved_value
            FROM offers o
            JOIN parcels p ON p.id = o.parcel_id
            {where_clause}
            """,
            params,
        )
        offers = cur.fetchone()

        cur.execute(
            f"""
            SELECT COUNT(*) AS closings
            FROM dispositions d
            JOIN parcels p ON p.id = d.parcel_id
            {where_clause} {joiner} d.closed_at >= {window}
            """,
            params,
        )
        closings = cur.fetchone()

        cur.execute(
            f"""
            SELECT COUNT(*) FILTER (WHERE i.status = 'completed') AS inspections_completed,
                   COUNT(*) FILTER (WHERE i.status = 'missed')    AS inspections_missed
            FROM inspections i
            JOIN parcels p ON p.id = i.parcel_id
            {where_clause} {joiner} i.scheduled_date >= {window}
            """,
            params,
        )
        inspections = cur.fetchone()

    return {
        "window_days": days,
        "acquisitions": acquisitions,
        "offers": offers,
        "closings": closings,
        "inspections": inspections,
    }


@router.get("/aging")
def aging_report(
    county: Optional[str] = Query(None),
    current_user: dict = Depends(require_role(*READ_ROLES)),
):
    """
    How long we've been holding what we hold.

    Holding cost is the quiet problem in land banking: every month a parcel
    sits, it accrues maintenance and mowing obligations and generates no tax
    revenue. Bucketing by age turns "we own 1,300 parcels" into "400 of them
    have been sitting over two years", which is a different conversation.

    Age is measured from the acquisition record where one exists, falling
    back to when the parcel row was first created.
    """
    with get_cursor() as cur:
        where_clause, params = _scoped(cur, current_user, county)
        joiner = "AND" if where_clause else "WHERE"

        cur.execute(
            f"""
            WITH held AS (
                SELECT p.id, p.county, p.assessed_value,
                       COALESCE(MIN(a.acquired_date), p.created_at::date) AS held_since
                FROM parcels p
                LEFT JOIN acquisitions a ON a.parcel_id = p.id
                {where_clause} {joiner} p.status <> 'sold'
                GROUP BY p.id, p.county, p.assessed_value, p.created_at
            )
            SELECT bucket,
                   COUNT(*)                          AS parcels,
                   COALESCE(SUM(assessed_value), 0)  AS assessed_value
            FROM (
                SELECT CASE
                    WHEN held_since > CURRENT_DATE - INTERVAL '6 months'  THEN '0-6 months'
                    WHEN held_since > CURRENT_DATE - INTERVAL '1 year'    THEN '6-12 months'
                    WHEN held_since > CURRENT_DATE - INTERVAL '2 years'   THEN '1-2 years'
                    WHEN held_since > CURRENT_DATE - INTERVAL '5 years'   THEN '2-5 years'
                    ELSE '5+ years'
                END AS bucket,
                assessed_value
                FROM held
            ) bucketed
            GROUP BY bucket
            ORDER BY CASE bucket
                WHEN '0-6 months'  THEN 1
                WHEN '6-12 months' THEN 2
                WHEN '1-2 years'   THEN 3
                WHEN '2-5 years'   THEN 4
                ELSE 5
            END
            """,
            params,
        )
        buckets = cur.fetchall()

    return {"buckets": buckets}


@router.get("/compliance")
def compliance_report(
    county: Optional[str] = Query(None),
    current_user: dict = Depends(require_role(*READ_ROLES)),
):
    """
    Everything currently out of compliance: open violations, overdue and
    upcoming inspections, expiring documents.

    This is the report that makes the inspections/violations/documents tables
    worth maintaining - it's the daily worklist rather than an archive.
    """
    with get_cursor() as cur:
        where_clause, params = _scoped(cur, current_user, county)
        joiner = "AND" if where_clause else "WHERE"

        cur.execute(
            f"""
            SELECT COUNT(*) FILTER (WHERE v.status = 'open')                                 AS open_violations,
                   COUNT(*) FILTER (WHERE v.status = 'open'
                                     AND v.reported_date < CURRENT_DATE - INTERVAL '90 days') AS open_over_90_days
            FROM violations v
            JOIN parcels p ON p.id = v.parcel_id
            {where_clause}
            """,
            params,
        )
        violations = cur.fetchone()

        cur.execute(
            f"""
            SELECT COUNT(*) FILTER (WHERE i.status = 'scheduled' AND i.scheduled_date < now())  AS overdue,
                   COUNT(*) FILTER (WHERE i.status = 'scheduled'
                                     AND i.scheduled_date BETWEEN now() AND now() + INTERVAL '7 days') AS due_this_week,
                   COUNT(*) FILTER (WHERE i.status = 'missed')                                  AS missed
            FROM inspections i
            JOIN parcels p ON p.id = i.parcel_id
            {where_clause}
            """,
            params,
        )
        inspections = cur.fetchone()

        cur.execute(
            f"""
            SELECT COUNT(*) FILTER (WHERE d.expires_at < now())                                        AS expired,
                   COUNT(*) FILTER (WHERE d.expires_at BETWEEN now() AND now() + INTERVAL '30 days')   AS expiring_30_days
            FROM documents d
            LEFT JOIN offers o ON o.id = d.offer_id
            LEFT JOIN acquisitions a ON a.id = d.acquisition_id
            LEFT JOIN parcels p ON p.id = COALESCE(d.parcel_id, o.parcel_id, a.parcel_id)
            {where_clause}
            """,
            params,
        )
        documents = cur.fetchone()

        # The worklist itself, not just counts.
        cur.execute(
            f"""
            SELECT v.id, v.parcel_id, p.address, p.county, v.code, v.description,
                   v.reported_date,
                   (CURRENT_DATE - v.reported_date) AS days_open
            FROM violations v
            JOIN parcels p ON p.id = v.parcel_id
            {where_clause} {joiner} v.status = 'open'
            ORDER BY v.reported_date
            LIMIT 100
            """,
            params,
        )
        oldest_open = cur.fetchall()

    return {
        "violations": violations,
        "inspections": inspections,
        "documents": documents,
        "oldest_open_violations": {"count": len(oldest_open), "results": oldest_open},
    }
