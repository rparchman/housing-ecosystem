"""
Unit tests for the acquisition -> offer -> approve -> close workflow
(api/routes/offers.py, api/routes/acquisitions.py). Route functions are
called directly with an explicit current_user, bypassing FastAPI's
Depends()-based auth — the auth dependency itself is covered separately by
inspecting api/auth.py's require_role() logic, not re-tested per route here.
"""
from fastapi import HTTPException
import pytest

from api.routes import offers, acquisitions


PARCEL_ID = "17-125-859-381"


def test_submit_offer_opens_new_disposition_when_none_exists(patch_get_cursor):
    patch_get_cursor.results = [
        # county is selected now because submit_offer reads county policy
        # (enabled programs, offer deadline) before accepting an offer.
        {"id": PARCEL_ID, "status": "available", "county": "Wayne"},
        None,                                        # no county_settings row -> defaults
        None,                                        # no open disposition yet
        {"id": 501},                                 # newly created disposition
        {
            "id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "program": "side_lot",
            "status": "submitted", "applicant_name": "Jane Doe",
            "applicant_email": "jane@example.com", "offer_amount": 500.0,
        },
    ]

    req = offers.OfferRequest(
        program="side_lot", applicant_name="Jane Doe", applicant_email="jane@example.com",
        applicant_phone=None, offer_amount=500.0, notes=None,
    )
    result = offers.submit_offer(PARCEL_ID, req, current_user=None)

    assert result["status"] == "submitted"
    assert result["disposition_id"] == 501
    # Parcel was 'available' -> should have been bumped to 'pending_sale'.
    update_calls = [c for c in patch_get_cursor.calls if "UPDATE parcels" in c[0]]
    assert len(update_calls) == 1


def test_submit_offer_rejects_invalid_program(patch_get_cursor):
    req = offers.OfferRequest(
        program="not_a_real_program", applicant_name="Jane Doe",
        applicant_email="jane@example.com", applicant_phone=None, offer_amount=None, notes=None,
    )
    with pytest.raises(HTTPException) as exc_info:
        offers.submit_offer(PARCEL_ID, req, current_user=None)
    assert exc_info.value.status_code == 400


def test_submit_offer_rejects_already_sold_parcel(patch_get_cursor):
    patch_get_cursor.results = [{"id": PARCEL_ID, "status": "sold"}]
    req = offers.OfferRequest(
        program="side_lot", applicant_name="Jane Doe", applicant_email="jane@example.com",
        applicant_phone=None, offer_amount=None, notes=None,
    )
    with pytest.raises(HTTPException) as exc_info:
        offers.submit_offer(PARCEL_ID, req, current_user=None)
    assert exc_info.value.status_code == 409


# approve/close now begin with _assert_parcel_county_access(), which issues
# two queries for a non-admin caller: the parcel's county, then that user's
# grant for it. Both must be queued ahead of the rows the handler itself
# consumes. COUNTY_OK is that pair.
COUNTY_OK = [{"county": "Wayne"}, {"granted": 1}]


def test_approve_offer_marks_approved_and_updates_disposition(patch_get_cursor, director_user):
    patch_get_cursor.results = [
        *COUNTY_OK,
        {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "status": "submitted", "score": None},
        None,  # no county_settings row -> defaults (score not required)
        {
            "id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "program": "side_lot",
            "status": "approved", "applicant_name": "Jane Doe",
            "applicant_email": "jane@example.com", "offer_amount": 500.0,
        },
    ]
    result = offers.approve_offer(PARCEL_ID, offers.ApproveRequest(offer_id=9001), current_user=director_user)
    assert result["status"] == "approved"

    disposition_calls = [c for c in patch_get_cursor.calls if "UPDATE dispositions" in c[0]]
    assert len(disposition_calls) == 1
    reject_calls = [c for c in patch_get_cursor.calls if "status = 'rejected'" in c[0]]
    assert len(reject_calls) == 1


def test_approve_offer_wrong_parcel_returns_404(patch_get_cursor, director_user):
    patch_get_cursor.results = [*COUNTY_OK, {"id": 9002, "parcel_id": "SOME-OTHER-PARCEL", "disposition_id": 502, "status": "submitted"}]
    with pytest.raises(HTTPException) as exc_info:
        offers.approve_offer(PARCEL_ID, offers.ApproveRequest(offer_id=9002), current_user=director_user)
    assert exc_info.value.status_code == 404


def test_approve_offer_already_decided_returns_409(patch_get_cursor, director_user):
    patch_get_cursor.results = [*COUNTY_OK, {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "status": "approved"}]
    with pytest.raises(HTTPException) as exc_info:
        offers.approve_offer(PARCEL_ID, offers.ApproveRequest(offer_id=9001), current_user=director_user)
    assert exc_info.value.status_code == 409


def test_close_disposition_marks_parcel_sold(patch_get_cursor, director_user):
    patch_get_cursor.results = [*COUNTY_OK, {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "status": "approved"}]
    result = offers.close_disposition(PARCEL_ID, offers.CloseRequest(offer_id=9001), current_user=director_user)
    assert result["status"] == "closed"
    sold_calls = [c for c in patch_get_cursor.calls if "UPDATE parcels" in c[0] and "sold" in c[0]]
    assert len(sold_calls) == 1


def test_close_disposition_requires_approved_offer(patch_get_cursor, director_user):
    patch_get_cursor.results = [*COUNTY_OK, {"id": 9003, "parcel_id": PARCEL_ID, "disposition_id": 503, "status": "submitted"}]
    with pytest.raises(HTTPException) as exc_info:
        offers.close_disposition(PARCEL_ID, offers.CloseRequest(offer_id=9003), current_user=director_user)
    assert exc_info.value.status_code == 409


def test_list_pending_offers_returns_results(patch_get_cursor, staff_user):
    patch_get_cursor.results = [
        [
            {"id": 9001, "parcel_id": PARCEL_ID, "address": "123 Main St", "disposition_id": 501,
             "program": "side_lot", "status": "submitted", "applicant_name": "Jane Doe",
             "applicant_email": "jane@example.com", "offer_amount": 500.0, "deadline_at": None,
             "created_at": "2026-08-01T00:00:00"},
        ],
    ]
    # county=None must be passed explicitly: calling the route function
    # directly bypasses FastAPI's dependency resolution, so an omitted
    # argument is the Query(None) sentinel object — which is truthy, and
    # would send this down the "caller named a county" branch.
    patch_get_cursor.results = [[{"county": "Wayne"}], *patch_get_cursor.results]
    result = offers.list_pending_offers(county=None, current_user=staff_user)
    assert result["count"] == 1
    assert result["results"][0]["parcel_id"] == PARCEL_ID
    select_calls = [c for c in patch_get_cursor.calls if "FROM offers" in c[0]]
    assert len(select_calls) == 1
    assert "IN ('submitted', 'under_review', 'scored')" in select_calls[0][0]


def test_list_pending_offers_without_county_scopes_to_granted_counties(patch_get_cursor, staff_user):
    """
    Omitting ?county must NOT return the statewide queue to a scoped user.
    Previously the access check only ran when a county was supplied, so
    dropping one query parameter leaked every county's offers.
    """
    patch_get_cursor.results = [
        [{"county": "Wayne"}],  # user_granted_counties
        [],                      # the offers query itself
    ]
    offers.list_pending_offers(county=None, current_user=staff_user)

    select_calls = [c for c in patch_get_cursor.calls if "FROM offers" in c[0]]
    assert len(select_calls) == 1
    sql, params = select_calls[0]
    assert "lower(p.county) = ANY(%(counties)s)" in sql
    assert params["counties"] == ["wayne"]


def test_list_pending_offers_with_no_grants_returns_empty(patch_get_cursor, staff_user):
    patch_get_cursor.results = [[]]  # no county grants at all
    result = offers.list_pending_offers(county=None, current_user=staff_user)

    assert result == {"count": 0, "results": []}
    # Fails closed: never even reaches the offers table.
    assert [c for c in patch_get_cursor.calls if "FROM offers" in c[0]] == []


def test_list_pending_offers_unscoped_for_admin(patch_get_cursor):
    from conftest import ADMIN_USER

    patch_get_cursor.results = [[]]
    offers.list_pending_offers(county=None, current_user=dict(ADMIN_USER))

    select_calls = [c for c in patch_get_cursor.calls if "FROM offers" in c[0]]
    assert len(select_calls) == 1
    # Admin is the one role that legitimately sees every county.
    assert "ANY(%(counties)s)" not in select_calls[0][0]


def test_approve_offer_rejected_for_other_county(patch_get_cursor, director_user):
    """
    A director is a statewide role name, not statewide authority: approving
    a parcel in a county they hold no grant for must 403.
    """
    patch_get_cursor.results = [
        {"county": "Genesee"},  # the parcel's county
        None,                    # no matching user_county_access row
    ]
    with pytest.raises(HTTPException) as exc_info:
        offers.approve_offer(PARCEL_ID, offers.ApproveRequest(offer_id=9001), current_user=director_user)

    assert exc_info.value.status_code == 403
    assert "Genesee" in exc_info.value.detail
    # Fails closed: no UPDATE ran.
    assert [c for c in patch_get_cursor.calls if "UPDATE offers" in c[0]] == []


# ---------------------------------------------------------------------
# County settings actually changing behaviour. These are the tests that
# make settings a control rather than a form: if any of them can be
# deleted without a route changing, the setting was decorative.
# ---------------------------------------------------------------------

def test_submit_offer_rejects_program_the_county_has_disabled(patch_get_cursor):
    patch_get_cursor.results = [
        {"id": PARCEL_ID, "status": "available", "county": "Wayne"},
        {"county": "Wayne", "enabled_programs": ["standard_sale"]},
    ]
    req = offers.OfferRequest(
        program="side_lot", applicant_name="Jane Doe", applicant_email="jane@example.com",
        applicant_phone=None, offer_amount=500.0, notes=None,
    )
    with pytest.raises(HTTPException) as exc_info:
        offers.submit_offer(PARCEL_ID, req, current_user=None)

    assert exc_info.value.status_code == 409
    # Rejected before anything was written - no half-opened disposition.
    assert [c for c in patch_get_cursor.calls if "INSERT INTO" in c[0]] == []


def test_submit_offer_uses_county_deadline_days(patch_get_cursor):
    patch_get_cursor.results = [
        {"id": PARCEL_ID, "status": "available", "county": "Wayne"},
        {"county": "Wayne", "offer_deadline_days": 7},
        None,
        {"id": 501},
        {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "program": "side_lot",
         "status": "submitted", "applicant_name": "Jane Doe",
         "applicant_email": "jane@example.com", "offer_amount": 500.0},
    ]
    req = offers.OfferRequest(
        program="side_lot", applicant_name="Jane Doe", applicant_email="jane@example.com",
        applicant_phone=None, offer_amount=500.0, notes=None,
    )
    offers.submit_offer(PARCEL_ID, req, current_user=None)

    insert = [c for c in patch_get_cursor.calls if "INSERT INTO offers" in c[0]][0]
    # The county's 7, not the 21-day default.
    assert insert[1]["deadline_days"] == 7


def test_approve_blocked_when_county_requires_a_score(patch_get_cursor, director_user):
    patch_get_cursor.results = [
        *COUNTY_OK,
        {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "status": "submitted", "score": None},
        {"county": "Wayne", "require_score_before_approval": True},
    ]
    with pytest.raises(HTTPException) as exc_info:
        offers.approve_offer(PARCEL_ID, offers.ApproveRequest(offer_id=9001), current_user=director_user)

    assert exc_info.value.status_code == 409
    assert "scored" in exc_info.value.detail
    # Fails closed: the approval did not partially apply.
    assert [c for c in patch_get_cursor.calls if "UPDATE offers" in c[0]] == []


def test_approve_allowed_once_scored(patch_get_cursor, director_user):
    patch_get_cursor.results = [
        *COUNTY_OK,
        {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "status": "scored", "score": 82.0},
        {"county": "Wayne", "require_score_before_approval": True},
        {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "program": "side_lot",
         "status": "approved", "applicant_name": "Jane Doe",
         "applicant_email": "jane@example.com", "offer_amount": 500.0},
    ]
    result = offers.approve_offer(PARCEL_ID, offers.ApproveRequest(offer_id=9001), current_user=director_user)
    assert result["status"] == "approved"


def test_score_offer_appends_rather_than_overwrites_notes(patch_get_cursor, staff_user):
    patch_get_cursor.results = [
        *COUNTY_OK,
        {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "status": "submitted",
         "score": None, "notes": "earlier reasoning"},
        {"id": 9001, "parcel_id": PARCEL_ID, "disposition_id": 501, "program": "side_lot",
         "status": "scored", "score": 82.0, "applicant_name": "Jane Doe",
         "applicant_email": "jane@example.com", "offer_amount": 500.0},
    ]
    result = offers.score_offer(
        PARCEL_ID, offers.ScoreRequest(offer_id=9001, score=82.0, notes="best fit"),
        current_user=staff_user,
    )
    assert result["status"] == "scored"

    sql, params = [c for c in patch_get_cursor.calls if "UPDATE offers" in c[0]][0]
    # A re-score must leave the earlier reasoning visible - overwriting it
    # erases the record of a changed mind, which is the auditable part.
    assert "notes ||" in sql
    assert "82.0" in params["stamp"]


def test_acquire_parcel_sets_status_under_review(patch_get_cursor, staff_user):
    patch_get_cursor.results = [
        {"id": PARCEL_ID},
        {
            "id": 701, "parcel_id": PARCEL_ID, "source": "tax_foreclosure",
            "acquired_date": "2026-01-01", "cost": 1000.0, "notes": None,
        },
    ]
    req = acquisitions.AcquireRequest(source="tax_foreclosure", acquired_date="2026-01-01", cost=1000.0)
    result = acquisitions.acquire_parcel(PARCEL_ID, req, current_user=staff_user)

    assert result["source"] == "tax_foreclosure"
    review_calls = [c for c in patch_get_cursor.calls if "under_review" in c[0]]
    assert len(review_calls) == 1


def test_acquire_parcel_not_found(patch_get_cursor, staff_user):
    patch_get_cursor.results = [None]
    req = acquisitions.AcquireRequest(source="donation", acquired_date="2026-01-01")
    with pytest.raises(HTTPException) as exc_info:
        acquisitions.acquire_parcel("does-not-exist", req, current_user=staff_user)
    assert exc_info.value.status_code == 404
