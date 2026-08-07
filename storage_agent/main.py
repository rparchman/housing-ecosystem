"""
Storage Optimization Agent — FastAPI service.

Runs on a daily interval (STORAGE_RUN_INTERVAL_SECONDS): identifies stale
parcels, compresses them into a local gzip archive, evicts the in-process
tile cache, deletes archive files past their retention window (dry_run
gated), and — only if a cold-storage bucket is actually configured —
uploads fresh archives to it (dry_run gated) and removes the local copy.

DISCLOSURE, same posture as every other agent's Dockerfile in this repo:
STORAGE_ARCHIVE_DIR defaults to a plain path inside the container
filesystem, not a mounted PersistentVolume — nothing in
helm/housing-ecosystem/templates/ provisions one for this agent today.
That means archives written by one pod restart do not survive the next
one. This is disclosed rather than silently assumed away; wiring a real
PVC (or going straight to S3-only, skipping local persistence entirely)
is a deliberate follow-up, not done here without being asked for it.
"""
import logging
import os
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Header, HTTPException, status

from api.db import get_cursor
from monitor_agent.actions import create_github_issue
from pipeline.utils.alert_service import AlertService
from storage_agent import cleanup, compress, config, migrate

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Storage Optimization Agent",
    version="1.0.0",
    description="Identifies stale parcel data, compresses it to a local archive, evicts the in-process tile cache, and (opt-in) migrates cold archives to cheaper storage. See module docstrings for the safety scope.",
)

_AGENT_TOKEN = os.environ.get("STORAGE_AGENT_TOKEN")
_settings = config.load_settings()
_alert = AlertService(
    slack_webhook=os.environ.get("SLACK_WEBHOOK"),
    email_sender=os.environ.get("EMAIL_SENDER"),
    email_password=os.environ.get("EMAIL_PASSWORD"),
    email_recipient=os.environ.get("EMAIL_RECIPIENT"),
)

_last_report: Optional[dict] = None
_scheduler: Optional[BackgroundScheduler] = None


def _run_cycle() -> dict:
    stale_rows = compress.identify_stale_parcels(get_cursor, _settings.stale_cutoff_days)

    compression = None
    migration = None
    if stale_rows:
        compression = compress.compress_dataset(stale_rows, _settings.archive_dir)
        migration = migrate.move_to_cold_storage(
            compression.archive_path, _settings.s3_bucket, _settings.s3_prefix,
            _settings.s3_storage_class, dry_run=_settings.dry_run,
        )
        if not migration.success:
            title = "[storage-agent] cold storage migration failed"
            body = f"{migration.source_path}: {migration.detail}"
            _alert.notify(title, body)
            if _settings.github_repo and _settings.github_token:
                create_github_issue(_settings.github_repo, _settings.github_token, title, body,
                                     labels=["storage-agent"], dry_run=_settings.dry_run)

    tile_cleanup = cleanup.cleanup_tile_cache()
    archive_cleanup = cleanup.cleanup_old_archives(
        _settings.archive_dir, _settings.archive_retention_days, dry_run=_settings.dry_run,
    )

    return {
        "stale_parcel_count": len(stale_rows),
        "compression": None if compression is None else {
            "parcel_count": compression.parcel_count,
            "archive_path": compression.archive_path,
            "raw_bytes": compression.raw_bytes,
            "compressed_bytes": compression.compressed_bytes,
            "ratio": compression.ratio,
        },
        "migration": None if migration is None else {
            "source_path": migration.source_path, "success": migration.success,
            "configured": migration.configured, "dry_run": migration.dry_run, "detail": migration.detail,
        },
        "tile_cache_cleanup": {
            "detail": tile_cleanup.detail, "success": tile_cleanup.success, "items_affected": tile_cleanup.items_affected,
        },
        "archive_cleanup": {
            "detail": archive_cleanup.detail, "success": archive_cleanup.success,
            "dry_run": archive_cleanup.dry_run, "items_affected": archive_cleanup.items_affected,
        },
    }


def _run_scheduled_cycle() -> None:
    global _last_report
    try:
        _last_report = _run_cycle()
        logger.info("storage_agent cycle complete: %d stale parcels", _last_report["stale_parcel_count"])
    except Exception:
        logger.exception("scheduled storage_agent cycle failed")


@app.on_event("startup")
def _start_scheduler() -> None:
    global _scheduler
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        _run_scheduled_cycle, trigger="interval",
        seconds=_settings.run_interval_seconds, id="storage_agent_cycle",
    )
    _scheduler.start()
    logger.info("storage_agent scheduler started: interval=%ds dry_run=%s", _settings.run_interval_seconds, _settings.dry_run)


@app.on_event("shutdown")
def _stop_scheduler() -> None:
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)


def _require_token(x_agent_token: Optional[str]) -> None:
    if not _AGENT_TOKEN:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "STORAGE_AGENT_TOKEN is not set — refusing to run an unauthenticated trigger endpoint.")
    if x_agent_token != _AGENT_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Agent-Token")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/config")
def get_config():
    return {
        "dry_run": _settings.dry_run,
        "stale_cutoff_days": _settings.stale_cutoff_days,
        "archive_dir": _settings.archive_dir,
        "archive_retention_days": _settings.archive_retention_days,
        "cold_storage_configured": _settings.s3_bucket is not None,
        "run_interval_seconds": _settings.run_interval_seconds,
    }


@app.post("/run")
def trigger_run(x_agent_token: Optional[str] = Header(default=None)):
    _require_token(x_agent_token)
    global _last_report
    _last_report = _run_cycle()
    return _last_report


@app.get("/status")
def get_status():
    if _last_report is None:
        return {"message": "No cycle has completed yet."}
    return _last_report
