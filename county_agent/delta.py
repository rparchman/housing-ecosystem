"""
Geometry + attribute hash delta detection — the genuinely new piece of
this agent. Nothing else in the codebase does this:

- pipeline/ingestion/dedup.py only collapses duplicate ids *within one
  fetch* (e.g. a shapefile listing the same parcel twice); it never
  compares against a previous run.
- db/seed.py's "stale row" cleanup is set-membership only (is this id
  still present in the current dataset at all) and unconditionally
  overwrites every field on every run regardless of whether anything
  actually changed.

This module computes a stable sha256 over each normalized parcel's
attributes + geometry, and classifies every incoming record as
created / updated / unchanged relative to the content_hash values
already stored in the database (db/migrations/0007_parcel_content_hash.sql).
"""
import hashlib
import json
from dataclasses import dataclass, field

# Fields that participate in the hash. Deliberately excludes "id" (that's
# the join key, not content) and anything not written by
# county_agent/db.py (e.g. updated_at, which changes on every write by
# definition and would make every record look "changed" forever).
_HASHED_FIELDS = ("county", "address", "zip", "zoning_code", "area_sqft", "assessed_value", "geometry")


def compute_content_hash(record: dict) -> str:
    """
    Stable across runs regardless of dict key order (json.dumps with
    sort_keys=True recurses into nested structures, including geometry's
    coordinate arrays' containing dicts) and regardless of Python dict
    iteration order more generally.
    """
    payload = {k: record.get(k) for k in _HASHED_FIELDS}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class DeltaResult:
    created: list[dict] = field(default_factory=list)
    updated: list[dict] = field(default_factory=list)
    unchanged_ids: list[str] = field(default_factory=list)
    deleted_ids: list[str] = field(default_factory=list)

    @property
    def to_write(self) -> list[dict]:
        """created + updated — the records that actually need a DB write this run."""
        return self.created + self.updated

    def summary(self) -> dict:
        return {
            "created": len(self.created),
            "updated": len(self.updated),
            "unchanged": len(self.unchanged_ids),
            "deleted": len(self.deleted_ids),
        }


def detect_deltas(normalized_records: list[dict], existing_hashes: dict[str, "str | None"]) -> DeltaResult:
    """
    normalized_records: output of normalize.normalize_features (each has
        an "id" field and the fields in _HASHED_FIELDS).
    existing_hashes: {parcel_id: content_hash_or_None} for every parcel
        currently in the DB for the county/source being processed — a
        None value means "row exists but was never hashed by this agent
        before" (e.g. written by db/seed.py), which is treated as
        "changed" so it gets a real hash on this pass, same as the
        migration's column comment documents.

    A parcel id present in existing_hashes but absent from
    normalized_records is classified as deleted — the caller decides
    whether to actually act on that (see county_agent/db.py's
    mark_stale_deleted, which is scoped per-source rather than the
    all-counties-at-once scope db/seed.py uses).
    """
    result = DeltaResult()
    seen_ids: set[str] = set()

    for record in normalized_records:
        parcel_id = record["id"]
        seen_ids.add(parcel_id)
        new_hash = compute_content_hash(record)
        record["_content_hash"] = new_hash  # stashed for db.py to persist without recomputing

        if parcel_id not in existing_hashes:
            result.created.append(record)
        elif existing_hashes[parcel_id] != new_hash:
            result.updated.append(record)
        else:
            result.unchanged_ids.append(parcel_id)

    result.deleted_ids = [pid for pid in existing_hashes if pid not in seen_ids]
    return result
