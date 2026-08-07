"""
Backfills real parcel geometry and lot area from a county GIS shapefile.

The scraped land bank dataset (db/seed.py) gives every parcel a single
lat/lon Point and leaves area_sqft null — the ePropertyPlus portals publish
an address, a price and a photo, but not a boundary or a lot size. That's
enough to put a pin on a map and not enough for the work land banks actually
do: side-lot programs are entirely about which lot touches which, and you
cannot answer that from a centroid.

This script joins the county GIS layer to `parcels` on parcel id and
upgrades each match from Point to the real POLYGON, filling area_sqft at the
same time.

Verified against data/raw/wayne/wayne_county_allcomm_n.shp via
db/inspect_gis.py — 768,119 polygons, and its `packedParc` column carries
the same 14-digit parcel ids already in the database (e.g. 44002010514002).
That file has NO zoning or owner column, so those stay null; filling them
needs a different source (the county assessor/equalization extract, not the
parcel boundary layer).

Reprojection is driven by the .prj sidecar rather than a hardcoded EPSG
number. The Wayne file is NAD83(HARN) StatePlane Michigan South in
International Feet, and there are several near-identical EPSG codes for
"Michigan South feet" that differ by datum realization; picking the wrong
one silently shifts every polygon by metres. Reading the WKT removes the
guess entirely.

Safe by default: reports what it would do and changes nothing unless you
pass --commit.

Usage:
    $env:DATABASE_URL = "postgresql://housing:Deeznuff1@127.0.0.1:5433/housing"
    python db/backfill_gis.py data/raw/wayne/wayne_county_allcomm_n.shp --county Wayne
    python db/backfill_gis.py data/raw/wayne/wayne_county_allcomm_n.shp --county Wayne --commit
"""
import argparse
import json
import os
import sys
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor, execute_batch

WGS84 = 4326
BATCH_SIZE = 500


def get_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL env var is not set.", file=sys.stderr)
        sys.exit(1)
    return url


def build_transformer(shp_path: Path):
    """
    Transformer from the shapefile's own declared CRS to WGS84, or None if
    it's already lat/lon. Reads the .prj WKT directly so no EPSG guessing.
    """
    prj = shp_path.with_suffix(".prj")
    if not prj.exists():
        print(f"WARNING: no .prj beside {shp_path.name} — assuming coordinates are already EPSG:4326.")
        return None

    from pyproj import CRS, Transformer

    src = CRS.from_wkt(prj.read_text(errors="replace"))
    if src.to_epsg() == WGS84:
        return None

    print(f"Reprojecting from: {src.name}")
    # always_xy keeps coordinate order as (lon, lat) on both sides, which is
    # what GeoJSON requires. Without it pyproj follows the CRS's own axis
    # order and silently produces (lat, lon) for some projections.
    return Transformer.from_crs(src, CRS.from_epsg(WGS84), always_xy=True).transform


def reproject_geometry(geom: dict, transform) -> dict:
    """Applies `transform` to every coordinate pair, preserving nesting."""
    if transform is None:
        return geom

    def walk(coords):
        # A coordinate pair is a flat [x, y]; anything else is a nested list
        # of rings/parts, so recurse until we hit numbers.
        if coords and isinstance(coords[0], (int, float)):
            x, y = transform(coords[0], coords[1])
            return [x, y]
        return [walk(c) for c in coords]

    return {"type": geom["type"], "coordinates": walk(geom["coordinates"])}


def load_target_ids(conn, county: str) -> set:
    """Parcel ids already in the database for this county — the join keys."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT id FROM parcels WHERE lower(county) = lower(%(county)s)",
            {"county": county},
        )
        return {row["id"] for row in cur.fetchall()}


def collect_matches(shp_path: Path, target_ids: set, transform) -> dict:
    """
    Two passes: match on the DBF attributes first, then decode geometry only
    for the records that matched.

    This is not just an optimisation. Reading shapes and records together
    (iterShapeRecords) walks all 768k geometries, and this pyshp version
    raises ShapefileException on any record with a null shape — which a
    county-wide extract inevitably contains, since not every parcel row has
    a digitised boundary. One bad record 300k deep killed the whole run.

    Decoding only the ~1.3k matches sidesteps every null shape we don't care
    about, and is dramatically faster besides. A null shape on a record we DO
    want is caught per-record below and counted, not fatal.

    Where a parcel id appears more than once (condos and splits do this),
    the largest polygon wins — that's the parent lot, which is the one worth
    showing on a map.
    """
    import shapefile  # pyshp

    reader = shapefile.Reader(str(shp_path))
    names = [f[0] for f in reader.fields[1:]]

    for required in ("packedParc",):
        if required not in names:
            print(
                f"ERROR: expected column '{required}' not in {shp_path.name}. "
                f"Found: {', '.join(names)}\n"
                "Run db/inspect_gis.py and adjust the column names below.",
                file=sys.stderr,
            )
            sys.exit(1)

    idx_parcel = names.index("packedParc")
    idx_area = names.index("Shape_STAr") if "Shape_STAr" in names else None
    idx_zip = names.index("propzip") if "propzip" in names else None

    # --- Pass 1: attributes only (no geometry decoding) ---
    candidates: dict = {}
    scanned = 0

    for i, record in enumerate(reader.iterRecords()):
        scanned += 1
        raw_id = record[idx_parcel]
        if raw_id in (None, ""):
            continue
        parcel_id = str(raw_id).strip().upper()
        if parcel_id not in target_ids:
            continue

        area = None
        if idx_area is not None:
            try:
                # Shape_STAr is in the projection's own units. This file is in
                # International Feet, so the value is already square feet —
                # no conversion. A metre-based source would need one.
                area = float(record[idx_area])
            except (TypeError, ValueError):
                area = None

        zip_code = None
        if idx_zip is not None:
            z = str(record[idx_zip] or "").strip()
            zip_code = z[:10] or None

        existing = candidates.get(parcel_id)
        if existing and (existing["area_sqft"] or 0) >= (area or 0):
            continue

        candidates[parcel_id] = {"index": i, "area_sqft": area, "zip": zip_code}

    print(f"Scanned {scanned:,} shapefile records; {len(candidates):,} id matches.")

    # --- Pass 2: decode geometry for matches only ---
    matches: dict = {}
    null_geoms = 0

    for parcel_id, info in candidates.items():
        try:
            geom = reader.shape(info["index"]).__geo_interface__
        except Exception:
            # Null/corrupt boundary on a parcel we wanted. Skip it rather
            # than abort — that parcel keeps its existing Point geometry.
            null_geoms += 1
            continue

        if not geom or not geom.get("coordinates"):
            null_geoms += 1
            continue

        matches[parcel_id] = {
            "id": parcel_id,
            "geom": json.dumps(reproject_geometry(geom, transform)),
            "area_sqft": info["area_sqft"],
            "zip": info["zip"],
        }

    if null_geoms:
        print(f"Skipped {null_geoms:,} matched parcels with no usable boundary.")
    return matches


def apply_updates(conn, matches: dict) -> int:
    """
    Writes geometry and area. COALESCE on area_sqft/zip means GIS only fills
    gaps and never overwrites a value the land bank source already provided —
    the scraped feed is authoritative for its own fields. Geometry IS
    overwritten, deliberately: a real boundary always beats a centroid.
    """
    sql = """
        UPDATE parcels SET
            geom       = ST_SetSRID(ST_GeomFromGeoJSON(%(geom)s), 4326),
            area_sqft  = COALESCE(area_sqft, %(area_sqft)s),
            zip        = COALESCE(zip, %(zip)s),
            updated_at = now()
        WHERE id = %(id)s
    """
    with conn.cursor() as cur:
        execute_batch(cur, sql, list(matches.values()), page_size=BATCH_SIZE)
        return len(matches)


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill parcel polygons and lot area from a county GIS shapefile.")
    parser.add_argument("shp_path", help="Path to the .shp file")
    parser.add_argument("--county", required=True, help="County name as stored in parcels.county (e.g. Wayne)")
    parser.add_argument("--commit", action="store_true", help="Actually write. Without this, reports and exits.")
    args = parser.parse_args()

    shp_path = Path(args.shp_path)
    if not shp_path.exists():
        print(f"ERROR: {shp_path} not found.", file=sys.stderr)
        sys.exit(1)

    conn = psycopg2.connect(get_database_url())
    conn.autocommit = False
    try:
        target_ids = load_target_ids(conn, args.county)
        print(f"{args.county} parcels in database: {len(target_ids):,}")
        if not target_ids:
            print("Nothing to match against — check the --county spelling against parcels.county.")
            return

        transform = build_transformer(shp_path)
        matches = collect_matches(shp_path, target_ids, transform)

        matched = len(matches)
        hit_rate = (matched / len(target_ids) * 100) if target_ids else 0
        with_area = sum(1 for m in matches.values() if m["area_sqft"])
        print(f"\nMatched {matched:,} of {len(target_ids):,} {args.county} parcels ({hit_rate:.1f}%).")
        print(f"  with lot area: {with_area:,}")
        print(f"  unmatched:     {len(target_ids) - matched:,} (stay as Point geometry)")

        if not matches:
            print("\nNo id overlap. The GIS parcel-id format probably differs from the scraped one —")
            print("compare a few values before assuming the file is wrong.")
            return

        if not args.commit:
            sample = list(matches)[:5]
            print(f"\nSample matched ids: {', '.join(sample)}")
            print("\nDRY RUN — nothing written. Re-run with --commit to apply.")
            return

        updated = apply_updates(conn, matches)
        conn.commit()
        print(f"\nUpdated {updated:,} parcels: Point -> POLYGON, lot area filled where missing.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
