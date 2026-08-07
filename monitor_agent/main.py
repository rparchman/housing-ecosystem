"""
Monitoring & Logging Agent — FastAPI service.

Unlike county_agent (weekly CronJob-triggered) and cicd_agent (triggered
by CI push/PR events), this agent's job is inherently periodic on a short
interval — "detect anomalies" only means something if it's actually
checking regularly, and a Kubernetes CronJob's minimum practical
granularity (usually treated as 1 minute) plus per-invocation pod
startup overhead makes it a worse fit than an in-process interval loop.
This reuses APScheduler (already a dependency — see
scheduler/scheduler_service.py) running inside the same process that
serves the FastAPI app, via APScheduler's BackgroundScheduler (not
BlockingScheduler, which would block the event loop and make /health
unreachable).

SAFETY — see monitor_agent/config.py's module docstring for the full
reasoning. Short version: dry_run defaults to True, every mutating action
is cooldown-gated and bounds-clamped, and Prometheus/Loki being
unconfigured is treated as "nothing to check" rather than an error.
"""
import logging
import os

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Header, HTTPException, status
from typing import Optional

from monitor_agent import config
from monitor_agent.cooldown import CooldownTracker
from monitor_agent.orchestrator import CheckSummary, run_check
from pipeline.utils.alert_service import AlertService

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Monitoring & Logging Agent",
    version="1.0.0",
    description="Polls Prometheus/Loki (if configured), alerts on anomalies, and optionally restarts/scales within safety bounds. See monitor_agent module docstrings for the safety design.",
)

_AGENT_TOKEN = os.environ.get("MONITOR_AGENT_TOKEN")
_settings = config.load_settings()
_cooldown = CooldownTracker(cooldown_seconds=_settings.cooldown_seconds)
_alert = AlertService(
    slack_webhook=os.environ.get("SLACK_WEBHOOK"),
    email_sender=os.environ.get("EMAIL_SENDER"),
    email_password=os.environ.get("EMAIL_PASSWORD"),
    email_recipient=os.environ.get("EMAIL_RECIPIENT"),
)

_last_check: Optional[CheckSummary] = None
_scheduler: Optional[BackgroundScheduler] = None


def _run_scheduled_check() -> None:
    global _last_check
    try:
        _last_check = run_check(_settings, _cooldown, _alert.notify)
        logger.info("check complete: %s", _last_check.summary())
    except Exception:
        logger.exception("scheduled check failed")


@app.on_event("startup")
def _start_scheduler() -> None:
    global _scheduler
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        _run_scheduled_check,
        trigger="interval",
        seconds=_settings.check_interval_seconds,
        id="monitor_agent_check",
    )
    _scheduler.start()
    logger.info("monitor_agent scheduler started: interval=%ds dry_run=%s", _settings.check_interval_seconds, _settings.dry_run)
    # Run once immediately on startup too (outside the interval schedule,
    # which by default fires interval seconds from now, not immediately) —
    # so /status has data right away and a broken PROMETHEUS_URL/LOKI_URL
    # config surfaces on deploy instead of staying silent for a full interval.
    _run_scheduled_check()


@app.on_event("shutdown")
def _stop_scheduler() -> None:
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)


def _require_token(x_agent_token: Optional[str]) -> None:
    if not _AGENT_TOKEN:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "MONITOR_AGENT_TOKEN is not set — refusing to run an unauthenticated trigger endpoint.")
    if x_agent_token != _AGENT_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Agent-Token")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/config")
def get_config():
    """Read-only visibility into what this instance is actually configured to do — no secrets included."""
    return {
        "dry_run": _settings.dry_run,
        "prometheus_configured": _settings.prometheus_url is not None,
        "loki_configured": _settings.loki_url is not None,
        "github_issues_configured": bool(_settings.github_repo and _settings.github_token),
        "check_interval_seconds": _settings.check_interval_seconds,
        "cooldown_seconds": _settings.cooldown_seconds,
        "scalable_deployments": list(config.SCALABLE_DEPLOYMENTS),
        "restartable_deployments": list(config.RESTARTABLE_DEPLOYMENTS),
    }


@app.post("/run")
def trigger_run(x_agent_token: Optional[str] = Header(default=None)):
    """
    On-demand check, e.g. for testing a new MONITOR_RULES_JSON without
    waiting for the next interval tick. Synchronous — a single check
    (a handful of bounded HTTP calls to Prometheus/Loki/GitHub, each with
    its own timeout) finishes well within a normal request timeout,
    unlike county_agent's multi-minute ingestion runs.
    """
    _require_token(x_agent_token)
    global _last_check
    _last_check = run_check(_settings, _cooldown, _alert.notify)
    return _last_check.summary()


@app.get("/status")
def get_status():
    if _last_check is None:
        return {"message": "No check has completed yet."}
    return _last_check.summary()
