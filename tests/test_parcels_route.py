"""
Unit tests for api/routes/parcels.py.

These call the route functions directly (they're plain Python functions —
no TestClient/HTTP layer needed) against a fake DB cursor from conftest.py,
so no real Postgres connection is required.
"""
from fastapi import HTTPException
import pytest

from api.routes import parcels


SAMPLE_PARCEL = {
    "parcel_id": "17-125-859-381",
    "county": "Ingham",
    "address": "2386 Oak Ave, Ingham County, MI",
    "zip": "48910",
    "owner": "Maria Jones",
    "zoning_code": "M1",
    "area_sqft": 4082,
    "assessed_value": 10214.51,
    "geometry": {"type": "Point", "coordinates": [-85.344086, 42.716066]},
    "landbank": {"program": "demo", "status": "sold"},
}


def test_list_parcels_returns_paginated_shape(patch_get_cursor):
    # First execute() is the count query, second is the SELECT.
    patch_get_cursor.results = [{"total": 1}, [SAMPLE_PARCEL]]

    result = parcels.list_parcels(
        page=1, limit=25, county=None, zoning_code=None, min_area=None, max_area=None
    )

    assert result["total"] == 1
    assert result["page"] == 1
    assert result["limit"] == 25
    assert result["results"] == [SAMPLE_PARCEL]
    # Two queries: count, then select.
    assert len(patch_get_cursor.calls) == 2


def test_list_parcels_applies_county_filter(patch_get_cursor):
    patch_get_cursor.results = [{"total": 0}, []]

    parcels.list_parcels(
        page=1, limit=25, county="Wayne", zoning_code=None, min_area=None, max_area=None
    )

    count_sql, count_params = patch_get_cursor.calls[0]
    assert "lower(p.county) = lower(%(county)s)" in count_sql
    assert count_params["county"] == "Wayne"


def test_list_parcels_pagination_offset(patch_get_cursor):
    patch_get_cursor.results = [{"total": 100}, []]

    parcels.list_parcels(
        page=3, limit=10, county=None, zoning_code=None, min_area=None, max_area=None
    )

    select_sql, select_params = patch_get_cursor.calls[1]
    assert select_params["limit"] == 10
    # page 3, limit 10 -> offset 20
    assert select_params["offset"] == 20


def test_list_parcels_applies_zip_filter(patch_get_cursor):
    patch_get_cursor.results = [{"total": 0}, []]

    parcels.list_parcels(
        page=1, limit=25, county=None, zip_code="48201", zoning_code=None,
        program=None, min_area=None, max_area=None, min_cost=None, max_cost=None,
    )

    count_sql, count_params = patch_get_cursor.calls[0]
    assert "p.zip = %(zip)s" in count_sql
    assert count_params["zip"] == "48201"


def test_list_parcels_applies_program_filter_and_joins_landbank_in_count(patch_get_cursor):
    patch_get_cursor.results = [{"total": 0}, []]

    parcels.list_parcels(
        page=1, limit=25, county=None, zip_code=None, zoning_code=None,
        program="auction", min_area=None, max_area=None, min_cost=None, max_cost=None,
    )

    count_sql, count_params = patch_get_cursor.calls[0]
    # The count query must join landbank_entries (aliased l) since the
    # program filter references l.program — otherwise this would fail
    # against a real DB with "column l.program does not exist".
    assert "LEFT JOIN landbank_entries l" in count_sql
    assert "lower(l.program) = lower(%(program)s)" in count_sql
    assert count_params["program"] == "auction"


def test_list_parcels_applies_cost_range_filter(patch_get_cursor):
    patch_get_cursor.results = [{"total": 0}, []]

    parcels.list_parcels(
        page=1, limit=25, county=None, zip_code=None, zoning_code=None,
        program=None, min_area=None, max_area=None, min_cost=1000, max_cost=50000,
    )

    count_sql, count_params = patch_get_cursor.calls[0]
    assert "p.assessed_value >= %(min_cost)s" in count_sql
    assert "p.assessed_value <= %(max_cost)s" in count_sql
    assert count_params["min_cost"] == 1000
    assert count_params["max_cost"] == 50000


def test_list_parcels_applies_allowlisted_sort(patch_get_cursor):
    patch_get_cursor.results = [{"total": 0}, []]

    parcels.list_parcels(
        page=1, limit=25, county=None, zip_code=None, zoning_code=None,
        program=None, min_area=None, max_area=None, min_cost=None, max_cost=None,
        sort="price_desc",
    )

    select_sql, _ = patch_get_cursor.calls[1]
    assert "ORDER BY p.assessed_value DESC NULLS LAST" in select_sql


def test_list_parcels_rejects_unknown_sort_falls_back_to_default(patch_get_cursor):
    # An unrecognized/malicious sort value must never be interpolated into
    # the query — it should silently fall back to the default ordering
    # rather than erroring or (worse) being used as raw SQL.
    patch_get_cursor.results = [{"total": 0}, []]

    parcels.list_parcels(
        page=1, limit=25, county=None, zip_code=None, zoning_code=None,
        program=None, min_area=None, max_area=None, min_cost=None, max_cost=None,
        sort="p.id; DROP TABLE parcels; --",
    )

    select_sql, _ = patch_get_cursor.calls[1]
    assert "ORDER BY p.id ASC" in select_sql
    assert "DROP TABLE" not in select_sql


def test_list_programs_returns_distinct_values(patch_get_cursor):
    patch_get_cursor.results = [[{"program": "auction"}, {"program": "demo"}, {"program": "rehab"}]]

    result = parcels.list_programs()

    assert result == {"programs": ["auction", "demo", "rehab"]}


def test_get_parcel_found(patch_get_cursor):
    patch_get_cursor.results = [SAMPLE_PARCEL]

    result = parcels.get_parcel("17-125-859-381")

    assert result == SAMPLE_PARCEL
    sql, params = patch_get_cursor.calls[0]
    # parcel_id is upper-cased before querying.
    assert params["parcel_id"] == "17-125-859-381"


def test_get_parcel_not_found_raises_404(patch_get_cursor):
    patch_get_cursor.results = [None]

    with pytest.raises(HTTPException) as exc_info:
        parcels.get_parcel("does-not-exist")

    assert exc_info.value.status_code == 404


def test_get_parcels_by_county(patch_get_cursor):
    patch_get_cursor.results = [[SAMPLE_PARCEL]]

    result = parcels.get_parcels_by_county("ingham")

    assert result["count"] == 1
    assert result["results"] == [SAMPLE_PARCEL]
