"""
Tests for the County Update Automation Agent (county_agent/).

Covers the genuinely new logic: retry/backoff (county_agent/retry.py,
the first retry mechanism anywhere in this codebase), delta detection
(county_agent/delta.py, the first content-hash-based change detection —
everything before this was either identity-based dedup within one batch,
in pipeline/ingestion/dedup.py, or set-membership staleness, in
db/seed.py), tile math (county_agent/tiles.py), and db.py's
per-source-scoped stale-row cleanup guard.

Every assertion in this file was hand-verified against the real modules
in this sandbox before being written here (no pip/pytest available in
this sandbox — psycopg2 isn't installable, so the logic was run directly
via a minimal psycopg2 stub, then transcribed into proper pytest form for
the real environment where psycopg2 and pytest are both installed,
matching the rest of this test suite's convention — see tests/conftest.py).
"""
import pytest

from county_agent.retry import retry
from county_agent.delta import compute_content_hash, detect_deltas
from county_agent.tiles import deg2num, num2deg, tile_bounds


# --- retry ------------------------------------------------------------

def test_retry_succeeds_after_transient_failures():
    calls = {"n": 0}
    sleeps = []

    @retry(attempts=3, base_delay=1.0, exceptions=(ValueError,), sleep_fn=sleeps.append)
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ValueError("transient")
        return "ok"

    assert flaky() == "ok"
    assert calls["n"] == 3
    assert len(sleeps) == 2  # slept between attempts 1->2 and 2->3, not after success


def test_retry_exhausts_attempts_and_reraises():
    calls = {"n": 0}

    @retry(attempts=2, base_delay=0.01, exceptions=(ValueError,), sleep_fn=lambda s: None)
    def always_fails():
        calls["n"] += 1
        raise ValueError("permanent")

    with pytest.raises(ValueError, match="permanent"):
        always_fails()
    assert calls["n"] == 2


def test_retry_does_not_catch_unlisted_exception_types():
    @retry(attempts=5, base_delay=0.01, exceptions=(ValueError,), sleep_fn=lambda s: None)
    def wrong_type():
        raise TypeError("not retryable")

    with pytest.raises(TypeError):
        wrong_type()


# --- delta.compute_content_hash ----------------------------------------

_BASE_RECORD = {
    "id": "A", "county": "Wayne", "address": "123 Main", "zip": "48201",
    "zoning_code": "R1", "area_sqft": 5000.0, "assessed_value": 10000.0,
    "geometry": {"type": "Point", "coordinates": [1, 2]},
}


def test_compute_content_hash_is_order_independent():
    reordered = {
        "geometry": {"coordinates": [1, 2], "type": "Point"},
        "assessed_value": 10000.0, "area_sqft": 5000.0, "zoning_code": "R1",
        "zip": "48201", "address": "123 Main", "county": "Wayne", "id": "A",
    }
    assert compute_content_hash(_BASE_RECORD) == compute_content_hash(reordered)


def test_compute_content_hash_detects_real_changes():
    changed = dict(_BASE_RECORD, assessed_value=99999.0)
    assert compute_content_hash(_BASE_RECORD) != compute_content_hash(changed)


def test_compute_content_hash_excludes_id():
    # id is the join key, not content — two records that differ only by id
    # should hash identically, since content_hash's job is "did this
    # parcel's DATA change", not "is this a different parcel" (that's
    # what the id/primary key is already for).
    other_id = dict(_BASE_RECORD, id="B")
    assert compute_content_hash(_BASE_RECORD) == compute_content_hash(other_id)


# --- delta.detect_deltas -------------------------------------------------

def test_detect_deltas_classifies_created_updated_unchanged_deleted():
    existing_hashes = {
        "A": compute_content_hash(_BASE_RECORD),  # unchanged
        "B": "stale-hash-does-not-match",          # updated
        "C": None,                                  # never hashed before -> treated as changed
        "Z": "some-hash",                           # absent from new fetch -> deleted
    }
    new_records = [
        dict(_BASE_RECORD, id="A"),
        dict(_BASE_RECORD, id="B", assessed_value=55555.0),
        dict(_BASE_RECORD, id="C"),
        dict(_BASE_RECORD, id="NEW"),
    ]

    result = detect_deltas(new_records, existing_hashes)

    assert [r["id"] for r in result.created] == ["NEW"]
    assert sorted(r["id"] for r in result.updated) == ["B", "C"]
    assert result.unchanged_ids == ["A"]
    assert result.deleted_ids == ["Z"]
    assert result.summary() == {"created": 1, "updated": 2, "unchanged": 1, "deleted": 1}


def test_detect_deltas_to_write_excludes_unchanged():
    existing_hashes = {"A": compute_content_hash(_BASE_RECORD)}
    new_records = [dict(_BASE_RECORD, id="A")]  # identical -> unchanged

    result = detect_deltas(new_records, existing_hashes)

    assert result.to_write == []  # nothing re-sent to the DB when nothing changed
    assert result.unchanged_ids == ["A"]


def test_detect_deltas_stashes_content_hash_for_db_writer():
    result = detect_deltas([dict(_BASE_RECORD, id="NEW")], {})
    assert "_content_hash" in result.created[0]
    assert result.created[0]["_content_hash"] == compute_content_hash(dict(_BASE_RECORD, id="NEW"))


# --- tiles: slippy-map tile math -----------------------------------------

def test_deg2num_matches_standard_osm_formula():
    # Independently re-derived from the standard OSM "Slippy map
    # tilenames" formula rather than asserted against a guessed value.
    import math
    lat_deg, lon_deg, zoom = 42.3314, -83.0458, 10
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    expected_x = int((lon_deg + 180.0) / 360.0 * n)
    expected_y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)

    assert deg2num(lat_deg, lon_deg, zoom) == (expected_x, expected_y)


def test_num2deg_deg2num_roundtrip_stays_in_same_tile():
    x, y = deg2num(42.3314, -83.0458, 10)
    lat, lon = num2deg(x, y, 10)  # NW corner of that tile
    assert deg2num(lat, lon, 10) == (x, y)


def test_tile_bounds_contains_source_point():
    x, y = deg2num(42.3314, -83.0458, 10)
    min_lon, min_lat, max_lon, max_lat = tile_bounds(x, y, 10)
    assert min_lon < max_lon and min_lat < max_lat
    assert min_lon <= -83.0458 <= max_lon
    assert min_lat <= 42.3314 <= max_lat


def test_tile_bounds_adjacent_tiles_share_exact_edge():
    x, y = deg2num(42.3314, -83.0458, 10)
    _, _, max_lon_here, _ = tile_bounds(x, y, 10)
    min_lon_next, _, _, _ = tile_bounds(x + 1, y, 10)
    assert abs(max_lon_here - min_lon_next) < 1e-9


def test_tile_bounds_zoom_zero_covers_full_longitude_range():
    min_lon, min_lat, max_lon, max_lat = tile_bounds(0, 0, 0)
    assert (min_lon, max_lon) == (-180.0, 180.0)
    # Web Mercator's well-known latitude cutoff, not +/-90 — asserting the
    # exact constant catches a wrong-projection bug, not just "some number".
    assert min_lat == pytest.approx(-85.0511287798066)
    assert max_lat == pytest.approx(85.0511287798066)


# --- db.mark_stale_deleted: per-source scoping guard --------------------

def test_mark_stale_deleted_refuses_empty_current_ids(patch_get_cursor):
    from county_agent.db import mark_stale_deleted

    deleted = mark_stale_deleted("wayne", [])

    assert deleted == 0
    # No DELETE should have been issued at all — this is the same
    # "empty dataset can't wipe everything" guard db/seed.py uses,
    # scoped per-county here instead of globally.
    assert patch_get_cursor.calls == []


def test_mark_stale_deleted_scopes_delete_to_one_county(patch_get_cursor):
    from county_agent.db import mark_stale_deleted

    patch_get_cursor.results = []  # rowcount is read from the cursor object, not fetch*
    patch_get_cursor.rowcount = 3

    deleted = mark_stale_deleted("wayne", ["A", "B"])

    assert deleted == 3
    sql, params = patch_get_cursor.calls[0]
    assert "DELETE FROM parcels" in sql
    assert "county" in sql.lower()
    assert params == {"county": "wayne", "ids": ["A", "B"]}
