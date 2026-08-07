"""
Configuration for the Storage Optimization Agent.

READ THIS FIRST — investigation before writing any of storage_agent/
confirmed three real gaps, handled the same honest way monitor_agent and
compute_agent handle their own missing infrastructure: report "not
available"/"not configured", don't fake it.

1. "Delete old tiles" — there is no persisted tile storage anywhere in
   this repo. county_agent/tiles.py generates map tiles as GeoJSON
   entirely in-process (`_tile_cache: dict`, a plain Python dict, module
   docstring: "In-memory cache ... Process-local by design"). There is no
   disk directory, S3 bucket, or CDN of tile files to clean up. cleanup.py
   below reuses `county_agent.tiles.invalidate_cache()` — the only real
   "tile storage" that exists — rather than inventing a file-deletion
   routine against storage that isn't there.
2. "Move cold data to cheaper storage tiers" — no object storage
   (S3/Azure Blob/GCS) is configured anywhere in this repo (confirmed by
   a repo-wide grep for boto3/s3:\/\/\/blob/GCS — zero real hits besides
   this agent's own new code and the `documents.storage_path` column
   comment noting it *could* hold an s3:// URI, which none currently do).
   STORAGE_S3_BUCKET/AWS credentials are optional and unset by default;
   migrate.py checks for them before attempting anything and reports
   "not configured" rather than erroring or silently no-op'ing.
3. "Compress parcel datasets" — there's no data warehouse/lake tooling in
   this repo to compress. What compress.py does for real: identify
   parcels whose `updated_at` hasn't moved in a long time (a real,
   indexed-adjacent column on the real `parcels` table), export them as
   JSON, and gzip that export to local disk. This is genuine, verifiable
   compression (Python's stdlib gzip, real byte-count before/after) of a
   real dataset — scoped honestly to what's actually compressible here,
   not a claim about some bigger pipeline that doesn't exist.

SAFETY: dry_run defaults to True, same posture as every other agent in
this repo — this agent's only genuinely destructive actions (deleting
old local archive files past retention, deleting a local file after a
successful cold-storage upload) are gated by it. Compressing/archiving
itself is additive (reads from Postgres, writes a new local file) and
never touches the original rows, so it's not gated by dry_run.
"""
import os
from dataclasses import dataclass
from typing import Optional


def _env_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    val = os.environ.get(name)
    if val is None:
        return default
    try:
        return int(val)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    dry_run: bool
    run_interval_seconds: int
    # A parcel whose updated_at is older than this many days is considered
    # "stale" and eligible for archive/compression.
    stale_cutoff_days: int
    # Local directory (inside the container) that compressed archives are
    # written to. Not a persistent volume by default — see main.py's
    # module docstring for the disclosure on that.
    archive_dir: str
    # Compressed archive files older than this are deleted by
    # cleanup.cleanup_old_archives(), gated by dry_run.
    archive_retention_days: int
    s3_bucket: Optional[str]
    s3_prefix: str
    # AWS credentials are read by boto3 itself from the standard
    # AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_DEFAULT_REGION env
    # vars if present — this agent doesn't handle them directly, it only
    # checks s3_bucket to decide whether cold storage is configured at
    # all before ever importing/calling boto3.
    s3_storage_class: str
    github_repo: Optional[str]
    github_token: Optional[str]


def load_settings() -> Settings:
    return Settings(
        dry_run=_env_bool("STORAGE_AGENT_DRY_RUN", True),
        run_interval_seconds=_env_int("STORAGE_RUN_INTERVAL_SECONDS", 86400),  # daily
        stale_cutoff_days=_env_int("STORAGE_STALE_CUTOFF_DAYS", 180),
        archive_dir=os.environ.get("STORAGE_ARCHIVE_DIR", "/app/data/archive"),
        archive_retention_days=_env_int("STORAGE_ARCHIVE_RETENTION_DAYS", 90),
        s3_bucket=os.environ.get("STORAGE_S3_BUCKET") or None,
        s3_prefix=os.environ.get("STORAGE_S3_PREFIX", "cold-archive/"),
        s3_storage_class=os.environ.get("STORAGE_S3_STORAGE_CLASS", "STANDARD_IA"),
        github_repo=os.environ.get("GITHUB_REPO") or None,
        github_token=os.environ.get("GITHUB_TOKEN") or None,
    )
