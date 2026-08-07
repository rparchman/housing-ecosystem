"""
Read-only inspector for a county GIS shapefile.

Prints the attribute schema, geometry type, CRS and a sample record so a
backfill/import can be written against the columns that are actually in the
file rather than guessed aliases. Touches nothing — no database connection,
no writes.

The Wayne file in this repo is named `wayne_county_allcomm_n`, which reads
more like an "all communities" municipal-boundary layer than a parcel layer.
That distinction decides whether it can be joined to `parcels` at all, and
it can't be settled without opening the .dbf — hence this script.

Usage:
    python db/inspect_gis.py data/raw/wayne/wayne_county_allcomm_n.shp
    python db/inspect_gis.py <path.shp> --samples 3
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

# pyshp exposes shape type ints; map the ones a county export realistically
# contains so the output says "POLYGON" rather than "5".
SHAPE_TYPES = {
    0: "NULL", 1: "POINT", 3: "POLYLINE", 5: "POLYGON", 8: "MULTIPOINT",
    11: "POINTZ", 13: "POLYLINEZ", 15: "POLYGONZ", 18: "MULTIPOINTZ",
    21: "POINTM", 23: "POLYLINEM", 25: "POLYGONM", 28: "MULTIPOINTM",
    31: "MULTIPATCH",
}

# DBF field type codes, so "C 40" reads as "text(40)".
FIELD_TYPES = {"C": "text", "N": "number", "F": "float", "L": "bool", "D": "date", "M": "memo"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect a shapefile's schema.")
    parser.add_argument("shp_path", help="Path to the .shp file")
    parser.add_argument("--samples", type=int, default=2, help="Sample records to print (default 2)")
    args = parser.parse_args()

    path = Path(args.shp_path)
    if not path.exists():
        print(f"ERROR: {path} not found.", file=sys.stderr)
        sys.exit(1)

    try:
        import shapefile  # pyshp
    except ImportError:
        print("ERROR: pyshp not installed. pip install -r requirements-dev.txt", file=sys.stderr)
        sys.exit(1)

    reader = shapefile.Reader(str(path))
    fields = reader.fields[1:]  # fields[0] is the DeletionFlag, not a real column

    print(f"File:      {path.name}")
    print(f"Records:   {len(reader):,}")
    print(f"Geometry:  {SHAPE_TYPES.get(reader.shapeType, reader.shapeType)}")
    print(f"BBox:      {reader.bbox}")

    prj = path.with_suffix(".prj")
    if prj.exists():
        prj_text = prj.read_text(errors="replace")
        # The projection name is the first quoted token in the WKT.
        name = prj_text.split('"')[1] if '"' in prj_text else prj_text[:80]
        print(f"CRS:       {name}")
        # Coordinates far outside lat/lon range mean this needs reprojecting
        # before it can be compared to the WGS84 points already in `parcels`.
        if reader.bbox and abs(reader.bbox[0]) > 180:
            print("           (projected, not lat/lon — needs reprojection to EPSG:4326)")
    else:
        print("CRS:       no .prj sidecar")

    print(f"\nFields ({len(fields)}):")
    for name, ftype, length, decimals in fields:
        readable = FIELD_TYPES.get(ftype, ftype)
        size = f"{length}.{decimals}" if decimals else str(length)
        print(f"  {name:<20} {readable:<8} {size}")

    print(f"\nSample records:")
    for i, rec in enumerate(reader.iterRecords()):
        if i >= args.samples:
            break
        print(f"  --- record {i} ---")
        for name, value in zip([f[0] for f in fields], rec):
            shown = "" if value is None else str(value).strip()
            if len(shown) > 60:
                shown = shown[:57] + "..."
            print(f"    {name:<20} {shown}")

    # Null-density per column decides what's actually worth backfilling: a
    # column that's 90% empty in the source can't fix a column that's 100%
    # empty in the database.
    print(f"\nNon-empty counts (first 2,000 records):")
    names = [f[0] for f in fields]
    filled = Counter()
    scanned = 0
    for rec in reader.iterRecords():
        scanned += 1
        for name, value in zip(names, rec):
            if value not in (None, "") and str(value).strip() != "":
                filled[name] += 1
        if scanned >= 2000:
            break
    for name in names:
        pct = (filled[name] / scanned * 100) if scanned else 0
        print(f"  {name:<20} {filled[name]:>6,} / {scanned:,}  ({pct:.0f}%)")


if __name__ == "__main__":
    main()
