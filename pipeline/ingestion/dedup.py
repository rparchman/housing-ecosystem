"""
Deduplicates normalized parcel records before they're written to the
database. Bulk imports (a whole-county shapefile, or a re-run of a partial
import) routinely contain the same parcel id more than once — this keeps
exactly one record per id, preferring the most complete one so a richer
later record doesn't get discarded in favor of a sparser earlier one.
"""
from typing import Iterable


def dedup_parcels(parcels: Iterable[dict], key: str = "id") -> list:
    """
    Returns one record per distinct `key` value. When duplicates are found,
    keeps whichever has more non-empty fields; ties are broken by keeping
    the later occurrence (treated as the more recent / authoritative one).
    Records missing `key` entirely are dropped.
    """
    best: dict = {}
    for record in parcels:
        k = record.get(key)
        if k is None:
            continue
        existing = best.get(k)
        if existing is None or _completeness(record) >= _completeness(existing):
            best[k] = record
    return list(best.values())


def _completeness(record: dict) -> int:
    return sum(1 for v in record.values() if v not in (None, "", [], {}))
