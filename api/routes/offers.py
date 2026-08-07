from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field

from api.access import assert_parcel_county_access
from api.auth import (
    get_current_user_optional,
    require_role,
    user_granted_counties,
    user_has_county_access,
)
from api.db import get_cursor
from api.rate_limit import rate_limit
from api import audit, county_settings

router = APIRouter()

VALID_PROGRAMS = {"side_lot", "standard_sale", "rfp", "demolition"}


# Moved to api/access.py so inspections, violations and documents enforce
# county isolation with the same implementation rather than three
# near-copies. Aliased here to keep the call sites below unchanged.
_assert_parcel_county_access = assert_parcel_county_access


# ---------------------------------------------------------------------
# POST /parcels/{id}/offer — public/applicant submits an offer
# ---------------------------------------------------------------------

class OfferRequest(BaseModel):
    program: str  # side_lot | standard_sale | rfp | demolition
    applicant_name: str
    applicant_email: EmailStr
    applicant_phone: Optional[str] = None
    offer_amount: Optional[float] = None
    notes: Optional[str] = None


class OfferOut(BaseModel):
    id: int
    parcel_id: str
    disposition_id: int
    program: str
    status: str
    applicant_name: str
    applicant_email: str
    offer_amount: Optional[float]


# ---------------------------------------------------------------------
# GET /parcels/offers/pending — admin dashboard: offers awaiting a
# decision, across all parcels. Path has two segments ("offers"/"pending")
# so it can never collide with GET /parcels/{parcel_id} (one segment),
# regardless of router registration order in api/server.py.
# ---------------------------------------------------------------------

@router.get("/offers/pending")
def list_pending_offers(
    county: Optional[str] = Query(None, description="Scope to one county — see County Dashboard"),
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    # A non-admin requesting a county they don't have explicit rights to
    # is rejected outright, rather than silently ignored or silently
    # returning unfiltered results — "county rights" needs to mean
    # something server-side, not just hide a nav link client-side.
    if county and not user_has_county_access(current_user["id"], current_user["role"], county):
        raise HTTPException(403, f"You don't have county rights for '{county}'")

    where = ["o.status IN ('submitted', 'under_review', 'scored')"]
    params: dict = {}
    if county:
        where.append("lower(p.county) = lower(%(county)s)")
        params["county"] = county
    elif current_user["role"] != "admin":
        # No explicit county filter: scope to everything this user is
        # granted, NOT to everything that exists. Previously the access
        # check above only fired when `county` was supplied, so omitting a
        # single query parameter returned the full statewide offer queue to
        # a staff account granted one county. Defaulting to "all counties"
        # is only correct for admin.
        granted = user_granted_counties(current_user["id"])
        if not granted:
            return {"count": 0, "results": []}
        where.append("lower(p.county) = ANY(%(counties)s)")
        params["counties"] = [c.lower() for c in granted]

    with get_cursor() as cur:
        cur.execute(
            f"""
            -- county and score are returned so the UI can apply county
            -- policy BEFORE offering an action. Without them the client
            -- cannot know that this county requires a recorded score, so
            -- the only way to discover it is to press Approve and receive a
            -- 409 - which reads as a bug rather than as policy working.
            SELECT o.id, o.parcel_id, p.address, p.county, o.disposition_id, o.program,
                   o.status, o.score, o.applicant_name, o.applicant_email,
                   o.offer_amount, o.deadline_at, o.submitted_at AS created_at
            FROM offers o
            JOIN parcels p ON p.id = o.parcel_id
            WHERE {' AND '.join(where)}
            ORDER BY o.deadline_at NULLS LAST, o.submitted_at
            """,
            params,
        )
        results = cur.fetchall()
    return {"count": len(results), "results": results}


@router.post(
    "/{parcel_id}/offer",
    response_model=OfferOut,
    status_code=201,
    # The only public, unauthenticated, state-creating endpoint in the API.
    # Without a limit, one script can open a disposition and flip every
    # parcel in a county to 'pending_sale', which is both a denial-of-service
    # against the staff queue and a corruption of inventory status that a
    # human then has to unpick by hand. 10/hour per IP is far above what a
    # real applicant needs and far below what spam requires to be effective.
    #
    # Per-worker, in-memory (see api/rate_limit.py) — the effective ceiling
    # is limit x workers x pods, not a hard cluster-wide 10. Swap in the
    # Redis-backed limiter that module describes if an exact bound is needed.
    dependencies=[Depends(rate_limit("offer_submit", limit=10, window_seconds=3600))],
)
def submit_offer(
    parcel_id: str,
    body: OfferRequest,
    current_user: Optional[dict] = Depends(get_current_user_optional),
):
    """
    Public endpoint (no auth required, but attaches the submitter's account
    if they're logged in so they can track application status later).
    Opens a disposition case for this parcel/program if one isn't already
    in progress.
    """
    if body.program not in VALID_PROGRAMS:
        raise HTTPException(400, f"program must be one of {sorted(VALID_PROGRAMS)}")

    with get_cursor(commit=True) as cur:
        cur.execute("SELECT id, status, county FROM parcels WHERE id = %(id)s", {"id": parcel_id})
        parcel = cur.fetchone()
        if parcel is None:
            raise HTTPException(404, "Parcel not found")
        if parcel["status"] == "sold":
            raise HTTPException(409, "This parcel has already been sold")

        settings = county_settings.load(cur, parcel["county"])

        # A county that has switched a program off shouldn't keep accepting
        # applications for it. Rejecting at submission is kinder than
        # accepting an offer nobody will ever action.
        if body.program not in (settings["enabled_programs"] or []):
            raise HTTPException(
                409,
                f"The '{body.program}' program is not currently offered in {parcel['county']} County.",
            )

        # Every offer gets a deadline from county policy. Previously
        # deadline_at was almost always null, which meant the scheduler's
        # deadline-reminder job had nothing to remind anyone about and offers
        # could sit indefinitely with no clock running.
        deadline_days = settings["offer_deadline_days"]

        # Reuse an open disposition for this parcel+program, or open one.
        cur.execute(
            """
            SELECT id FROM dispositions
            WHERE parcel_id = %(parcel_id)s AND type = %(program)s
              AND status IN ('draft', 'in_review')
            ORDER BY created_at DESC LIMIT 1
            """,
            {"parcel_id": parcel_id, "program": body.program},
        )
        disposition = cur.fetchone()

        if disposition is None:
            cur.execute(
                """
                INSERT INTO dispositions (parcel_id, type, status)
                VALUES (%(parcel_id)s, %(program)s, 'in_review')
                RETURNING id
                """,
                {"parcel_id": parcel_id, "program": body.program},
            )
            disposition = cur.fetchone()

        cur.execute(
            """
            INSERT INTO offers (
                parcel_id, disposition_id, applicant_user_id, applicant_name,
                applicant_email, applicant_phone, offer_amount, program, notes,
                deadline_at
            )
            VALUES (
                %(parcel_id)s, %(disposition_id)s, %(applicant_user_id)s, %(applicant_name)s,
                %(applicant_email)s, %(applicant_phone)s, %(offer_amount)s, %(program)s, %(notes)s,
                now() + make_interval(days => %(deadline_days)s)
            )
            RETURNING id, parcel_id, disposition_id, program, status, applicant_name,
                      applicant_email, offer_amount
            """,
            {
                "parcel_id": parcel_id,
                "disposition_id": disposition["id"],
                "applicant_user_id": current_user["id"] if current_user else None,
                "applicant_name": body.applicant_name,
                "applicant_email": body.applicant_email,
                "applicant_phone": body.applicant_phone,
                "offer_amount": body.offer_amount,
                "program": body.program,
                "notes": body.notes,
                "deadline_days": deadline_days,
            },
        )
        offer = cur.fetchone()

        if parcel["status"] == "available":
            cur.execute(
                "UPDATE parcels SET status = 'pending_sale', updated_at = now() WHERE id = %(id)s",
                {"id": parcel_id},
            )

    audit.record(
        "create", "offer", str(offer["id"]),
        actor_user_id=current_user["id"] if current_user else None,
        after=dict(offer),
    )

    return offer


# ---------------------------------------------------------------------
# POST /parcels/{id}/score — record a scoring decision against an offer
# ---------------------------------------------------------------------

class ScoreRequest(BaseModel):
    offer_id: int
    score: float = Field(..., ge=0, le=100, description="0-100")
    notes: Optional[str] = Field(None, description="Why this score. Strongly recommended.")


@router.post("/{parcel_id}/score", response_model=OfferOut)
def score_offer(
    parcel_id: str,
    body: ScoreRequest,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    """
    Score an offer, moving it from 'submitted'/'under_review' to 'scored'.

    `offers.score` has existed in the schema since the beginning and nothing
    ever wrote to it, which meant approvals carried no recorded reasoning.
    That matters more here than in most systems: land banks dispose of public
    assets, often below market, and "why did this applicant get the lot and
    not that one" is a question that arrives from a losing applicant, a
    reporter, or a FOIA request. A number plus a note, attributed and
    timestamped, is the difference between a defensible decision and a
    contested one.

    Scoring is deliberately NOT automatic. What earns points differs by
    program - side-lot eligibility is mostly adjacency, an RFP weighs
    development capacity and financing - and encoding one rubric for all of
    them would produce numbers that look objective while being wrong. Staff
    apply the county's rubric; the system records what they decided.
    """
    with get_cursor(commit=True) as cur:
        _assert_parcel_county_access(cur, parcel_id, current_user)

        cur.execute(
            """
            SELECT id, parcel_id, disposition_id, status, score, notes
            FROM offers WHERE id = %(id)s
            """,
            {"id": body.offer_id},
        )
        offer = cur.fetchone()
        if offer is None or offer["parcel_id"] != parcel_id:
            raise HTTPException(404, "Offer not found for this parcel")
        if offer["status"] not in ("submitted", "under_review", "scored"):
            raise HTTPException(409, f"Offer is already {offer['status']}, cannot be scored")

        before = dict(offer)

        # Appended, not replaced: a re-score should leave the earlier
        # reasoning visible. Overwriting it would erase the record of a
        # changed mind, which is the part an auditor cares about.
        cur.execute(
            """
            UPDATE offers
            SET score  = %(score)s,
                status = 'scored',
                notes  = CASE
                    WHEN %(notes)s IS NULL THEN notes
                    WHEN notes IS NULL OR notes = '' THEN %(stamp)s
                    ELSE notes || E'\n' || %(stamp)s
                END
            WHERE id = %(id)s
            RETURNING id, parcel_id, disposition_id, program, status,
                      applicant_name, applicant_email, offer_amount
            """,
            {
                "id": body.offer_id,
                "score": body.score,
                "notes": body.notes,
                "stamp": f"[score {body.score} by {current_user['email']}] {body.notes or ''}".strip(),
            },
        )
        updated = cur.fetchone()

    audit.record(
        "score", "offer", str(body.offer_id),
        actor_user_id=current_user["id"], before=before, after=dict(updated),
    )
    return updated


# ---------------------------------------------------------------------
# POST /parcels/{id}/approve — staff/director approves one offer,
# rejects the rest on the same disposition
# ---------------------------------------------------------------------

class ApproveRequest(BaseModel):
    offer_id: int


@router.post("/{parcel_id}/approve", response_model=OfferOut)
def approve_offer(
    parcel_id: str,
    body: ApproveRequest,
    current_user: dict = Depends(require_role("director", "admin")),
):
    with get_cursor(commit=True) as cur:
        county = _assert_parcel_county_access(cur, parcel_id, current_user)

        cur.execute(
            "SELECT id, parcel_id, disposition_id, status, score FROM offers WHERE id = %(id)s",
            {"id": body.offer_id},
        )
        offer = cur.fetchone()
        if offer is None or offer["parcel_id"] != parcel_id:
            raise HTTPException(404, "Offer not found for this parcel")
        if offer["status"] not in ("submitted", "under_review", "scored"):
            raise HTTPException(409, f"Offer is already {offer['status']}, cannot approve")

        # County policy can require that an offer be scored before it can be
        # approved. Off by default so this changes nothing for anyone who
        # hasn't opted in, but a county that turns it on gets a hard
        # guarantee that no disposition was approved without a recorded
        # justification - which is the whole point of having the control.
        settings = county_settings.load(cur, county)
        if settings["require_score_before_approval"] and offer["score"] is None:
            raise HTTPException(
                409,
                f"{county} County requires an offer to be scored before approval. "
                f"POST /parcels/{parcel_id}/score first.",
            )

        before = dict(offer)

        cur.execute(
            """
            UPDATE offers SET status = 'approved', decided_at = now(), decided_by = %(decided_by)s
            WHERE id = %(id)s
            RETURNING id, parcel_id, disposition_id, program, status, applicant_name,
                      applicant_email, offer_amount
            """,
            {"id": body.offer_id, "decided_by": current_user["id"]},
        )
        updated_offer = cur.fetchone()

        # Reject the other open offers on the same disposition.
        cur.execute(
            """
            UPDATE offers SET status = 'rejected', decided_at = now(), decided_by = %(decided_by)s
            WHERE disposition_id = %(disposition_id)s AND id != %(offer_id)s
              AND status IN ('submitted', 'under_review', 'scored')
            """,
            {
                "disposition_id": offer["disposition_id"],
                "offer_id": body.offer_id,
                "decided_by": current_user["id"],
            },
        )

        cur.execute(
            """
            UPDATE dispositions SET status = 'approved', approved_by = %(approved_by)s, updated_at = now()
            WHERE id = %(id)s
            """,
            {"id": offer["disposition_id"], "approved_by": current_user["id"]},
        )

    audit.record(
        "approve", "offer", str(body.offer_id),
        actor_user_id=current_user["id"], before=before, after=dict(updated_offer),
    )

    return updated_offer


# ---------------------------------------------------------------------
# POST /parcels/{id}/close — finalize the sale: disposition closed,
# parcel marked sold
# ---------------------------------------------------------------------

class CloseRequest(BaseModel):
    offer_id: int


@router.post("/{parcel_id}/close")
def close_disposition(
    parcel_id: str,
    body: CloseRequest,
    current_user: dict = Depends(require_role("director", "admin")),
):
    with get_cursor(commit=True) as cur:
        _assert_parcel_county_access(cur, parcel_id, current_user)

        cur.execute(
            "SELECT id, parcel_id, disposition_id, status FROM offers WHERE id = %(id)s",
            {"id": body.offer_id},
        )
        offer = cur.fetchone()
        if offer is None or offer["parcel_id"] != parcel_id:
            raise HTTPException(404, "Offer not found for this parcel")
        if offer["status"] != "approved":
            raise HTTPException(409, "Only an approved offer can be closed")

        cur.execute(
            """
            UPDATE dispositions SET status = 'closed', closed_at = now(), updated_at = now()
            WHERE id = %(id)s
            """,
            {"id": offer["disposition_id"]},
        )
        cur.execute(
            "UPDATE parcels SET status = 'sold', updated_at = now() WHERE id = %(id)s",
            {"id": parcel_id},
        )

    audit.record(
        "close", "disposition", str(offer["disposition_id"]),
        actor_user_id=current_user["id"], after={"parcel_id": parcel_id, "offer_id": body.offer_id},
    )

    return {"parcel_id": parcel_id, "disposition_id": offer["disposition_id"], "status": "closed"}
