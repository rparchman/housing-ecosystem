"""
Tests for the GIS ingestion utilities (pipeline/ingestion/) added to support
bulk parcel import: normalize_feature (field-mapping across inconsistent
county GIS column names), dedup_parcels (collapse duplicate parcel ids,
keeping the most complete record), bulk_upsert_parcels (per-record SAVEPOINT
so one bad record doesn't abort the whole batch), and
reproject_geometry (coordinate transform used for shapefiles that aren't
already in EPSG:4326).

pyshp/pyproj aren't installed in this environment (no network access to
pip), so shapefile_to_geojson.read_shapefile_as_geojson itself isn't
exercised end-to-end here — reproject_geometry, the part of that module with
real transformation logic, is tested directly with a fake transformer
implementing the same `.transform(x, y) -> (x, y)` interface pyproj uses.
"""
import pytest

from pipeline.ingestion.parcel_normalizer import normalize_feature
from pipeline.ingestion.dedup import dedup_parcels
from pipeline.ingestion.db_writer import bulk_upsert_parcels
from pipeline.ingestion.shapefile_to_geojson import reproject_geometry


# --- normalize_feature ---------------------------------------------------

def test_normalize_feature_maps_common_column_aliases():
    feature = {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [-83.05, 42.33]},
        "properties": {
            "PARCELID": "17-125-859-381",
            "COUNTY": "Wayne",
            "SITUS": "123 Main St",
            "ZONING": "R1",
            "ACREAGE": "2",
            "TOTALVALUE": "45000",
        },
    }
    result = normalize_feature(feature)

    assert result["id"] == "17-125-859-381"
    assert result["county"] == "Wayne"
    assert result["address"] == "123 Main St"
    assert result["zoning_code"] == "R1"
    assert result["area_sqft"] == pytest.approx(2 * 43560)
    assert result["assessed_value"] == 45000.0
    assert result["geometry"] == feature["geometry"]


def test_normalize_feature_prefers_explicit_field_map_over_aliases():
    feature = {"properties": {"PARCELID": "wrong", "MYID": "17-125-859-381"}, "geometry": None}
    result = normalize_feature(feature, field_map={"id": "MYID"})
    assert result["id"] == "17-125-859-381"


def test_normalize_feature_returns_none_when_no_id_found():
    feature = {"properties": {"COUNTY": "Wayne"}, "geometry": None}
    assert normalize_feature(feature) is None


def test_normalize_feature_uses_area_sqft_directly_when_present_no_double_conversion():
    feature = {"properties": {"PIN": "abc", "AREA_SQFT": "5000", "ACREAGE": "99"}, "geometry": None}
    result = normalize_feature(feature)
    # AREA_SQFT should win outright — ACREAGE must not also be applied/added.
    assert result["area_sqft"] == 5000.0


def test_normalize_feature_ignores_unparseable_numeric_fields():
    feature = {"properties": {"PIN": "abc", "TOTALVALUE": "N/A"}, "geometry": None}
    result = normalize_feature(feature)
    assert result["assessed_value"] is None


# --- dedup_parcels ---------------------------------------------------------

def test_dedup_parcels_keeps_most_complete_record():
    records = [
        {"id": "A", "county": "Wayne", "address": None},
        {"id": "A", "county": "Wayne", "address": "123 Main St"},
    ]
    result = dedup_parcels(records)
    assert len(result) == 1
    assert result[0]["address"] == "123 Main St"


def test_dedup_parcels_drops_records_without_key():
    records = [{"id": None, "county": "Wayne"}, {"id": "A", "county": "Wayne"}]
    result = dedup_parcels(records)
    assert len(result) == 1
    assert result[0]["id"] == "A"


def test_dedup_parcels_distinct_ids_all_kept():
    records = [{"id": "A"}, {"id": "B"}, {"id": "C"}]
    assert len(dedup_parcels(records)) == 3


# --- bulk_upsert_parcels (SAVEPOINT-based partial-failure handling) -------

class FailableCursor:
    """
    A minimal cursor double that mimics psycopg2 SAVEPOINT semantics well
    enough to test bulk_upsert_parcels' per-record error isolation: execute()
    raises for any parcel id in `fail_ids`, and every SQL statement is
    recorded so the savepoint/rollback/release sequence can be asserted.
    """
    def __init__(self, fail_ids=()):
        self.fail_ids = set(fail_ids)
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append(sql.strip().split("\n")[0].strip())
        if params and params.get("id") in self.fail_ids and "INSERT INTO parcels" in sql:
            raise RuntimeError(f"simulated FK violation for {params['id']}")


def test_bulk_upsert_parcels_all_succeed():
    cur = FailableCursor()
    parcels = [
        {"id": "A", "county": "Wayne", "geometry": {"type": "Point", "coordinates": [1, 2]}},
        {"id": "B", "county": "Wayne", "geometry": None},
    ]
    written, errors = bulk_upsert_parcels(cur, parcels)
    assert written == 2
    assert errors == []
    # Every successful record releases its savepoint, never rolls back.
    assert cur.calls.count("ROLLBACK TO SAVEPOINT parcel_upsert") == 0
    assert cur.calls.count("RELEASE SAVEPOINT parcel_upsert") == 2


def test_bulk_upsert_parcels_isolates_one_bad_record():
    cur = FailableCursor(fail_ids={"B"})
    parcels = [{"id": "A"}, {"id": "B"}, {"id": "C"}]
    written, errors = bulk_upsert_parcels(cur, parcels)

    assert written == 2
    assert len(errors) == 1
    assert errors[0]["id"] == "B"
    assert "simulated FK violation" in errors[0]["error"]
    # The bad record rolled back to its savepoint instead of aborting the batch.
    assert cur.calls.count("ROLLBACK TO SAVEPOINT parcel_upsert") == 1
    assert cur.calls.count("RELEASE SAVEPOINT parcel_upsert") == 2


# --- reproject_geometry ----------------------------------------------------

class OffsetTransformer:
    """Fake pyproj-style transformer: shifts every coordinate by a fixed offset."""
    def transform(self, x, y):
        return x + 1000, y + 2000


def test_reproject_geometry_point():
    geom = {"type": "Point", "coordinates": [1.0, 2.0]}
    result = reproject_geometry(geom, OffsetTransformer())
    assert result["coordinates"] == [1001.0, 2002.0]
    assert result["type"] == "Point"


def test_reproject_geometry_polygon_nested_rings():
    geom = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]],
    }
    result = reproject_geometry(geom, OffsetTransformer())
    assert result["coordinates"] == [[[1000, 2000], [1001, 2000], [1001, 2001], [1000, 2000]]]
