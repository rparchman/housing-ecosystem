"""
Insurance & Risk Agent — FastAPI service.

Runs a daily static scan of this repo's own IaC/dependency manifests
(risk_agent/scan.py), tracks findings as deduped GitHub issues above a
severity threshold, and can generate an insurer-facing markdown report
on demand.
"""
import logging
import os
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Header, HTTPException, status

from risk_agent import config, report, scan

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Insurance & Risk Agent",
    version="1.0.0",
    description="Statically scans this repo's Helm chart, Dockerfiles, and dependency manifests for common security-posture gaps, tracks findings as GitHub issues, and generates insurer-facing compliance reports. See module docstrings for the safety scope.",
)

_AGENT_TOKEN = os.environ.get("RISK_AGENT_TOKEN")
_settings = config.load_settings()

_last_report: Optional[dict] = None
_scheduler: Optional[BackgroundScheduler] = None


def _run_cycle() -> dict:
    findings = scan.run_all_scans(_settings.repo_root)
    tracked = report.track_findings(findings, _settings.github_repo, _settings.github_token, dry_run=_settings.dry_run)
    markdown = report.generate_compliance_report(findings)

    return {
        "finding_count": len(findings),
        "findings": [{"check": f.check, "severity": f.severity, "target": f.target, "detail": f.detail} for f in findings],
        "issues_tracked": len(tracked),
        "report_markdown": markdown,
    }


def _run_scheduled_cycle() -> None:
    global _last_report
    try:
        _last_report = _run_cycle()
        logger.info("risk_agent cycle complete: %d findings", _last_report["finding_count"])
    except Exception:
        logger.exception("scheduled risk_agent cycle failed")


@app.on_event("startup")
def _start_scheduler() -> None:
    global _scheduler
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        _run_scheduled_cycle, trigger="interval",
        seconds=_settings.run_interval_seconds, id="risk_agent_cycle",
    )
    _scheduler.start()
    logger.info("risk_agent scheduler started: interval=%ds dry_run=%s", _settings.run_interval_seconds, _settings.dry_run)


@app.on_event("shutdown")
def _stop_scheduler() -> None:
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)


def _require_token(x_agent_token: Optional[str]) -> None:
    if not _AGENT_TOKEN:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "RISK_AGENT_TOKEN is not set — refusing to run an unauthenticated trigger endpoint.")
    if x_agent_token != _AGENT_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Agent-Token")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/config")
def get_config():
    return {
        "dry_run": _settings.dry_run,
        "repo_root": _settings.repo_root,
        "run_interval_seconds": _settings.run_interval_seconds,
        "github_configured": bool(_settings.github_repo and _settings.github_token),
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


@app.get("/report")
def get_report_markdown():
    findings = scan.run_all_scans(_settings.repo_root)
    return {"report_markdown": report.generate_compliance_report(findings)}
