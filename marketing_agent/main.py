"""
Marketing & Outreach Agent — FastAPI service.

CRUD-style endpoints for the CRM (contacts, events, segments, demo
scheduling) plus a daily scheduled follow-up cycle (stale contacts get
a generated outreach email — dry_run gated on the actual send, see
config.py's module docstring).
"""
import logging
import os
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Header, HTTPException, status
from pydantic import BaseModel

from api.db import get_cursor
from marketing_agent import config, crm, scheduler

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Marketing & Outreach Agent",
    version="1.0.0",
    description="Maintains a CRM of prospective-county contacts, segments them by onboarding status, schedules demos, and runs an automatic stale-contact follow-up cycle. See module docstrings for the safety scope.",
)

_AGENT_TOKEN = os.environ.get("MARKETING_AGENT_TOKEN")
_settings = config.load_settings()

_last_report: Optional[dict] = None
_scheduler: Optional[BackgroundScheduler] = None


def _run_cycle() -> dict:
    outcomes = scheduler.run_followup_cycle(
        get_cursor, _settings.followup_after_days, _settings.email_sender, _settings.email_password,
        _settings.smtp_server, _settings.smtp_port, dry_run=_settings.dry_run,
    )
    segments = crm.segment_by_onboarding_status(get_cursor)
    return {
        "followups": [{"contact_id": o.contact_id, "county": o.county, "sent": o.sent, "detail": o.detail} for o in outcomes],
        "segments": segments,
    }


def _run_scheduled_cycle() -> None:
    global _last_report
    try:
        _last_report = _run_cycle()
        logger.info("marketing_agent cycle complete: %d followups", len(_last_report["followups"]))
    except Exception:
        logger.exception("scheduled marketing_agent cycle failed")


@app.on_event("startup")
def _start_scheduler() -> None:
    global _scheduler
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        _run_scheduled_cycle, trigger="interval",
        seconds=_settings.run_interval_seconds, id="marketing_agent_cycle",
    )
    _scheduler.start()
    logger.info("marketing_agent scheduler started: interval=%ds dry_run=%s", _settings.run_interval_seconds, _settings.dry_run)


@app.on_event("shutdown")
def _stop_scheduler() -> None:
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)


def _require_token(x_agent_token: Optional[str]) -> None:
    if not _AGENT_TOKEN:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "MARKETING_AGENT_TOKEN is not set — refusing to run an unauthenticated trigger endpoint.")
    if x_agent_token != _AGENT_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Agent-Token")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/config")
def get_config():
    return {
        "dry_run": _settings.dry_run,
        "followup_after_days": _settings.followup_after_days,
        "email_configured": bool(_settings.email_sender and _settings.email_password),
        "run_interval_seconds": _settings.run_interval_seconds,
    }


class ContactUpsertRequest(BaseModel):
    county: str
    contact_email: str
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    segment: Optional[str] = None
    notes: Optional[str] = None


@app.post("/contacts")
def upsert_contact(body: ContactUpsertRequest):
    result = crm.upsert_contact(get_cursor, body.county, body.contact_email, body.contact_name,
                                 body.contact_phone, body.segment, body.notes)
    return {"contact_id": result.contact_id, "created": result.created}


@app.get("/contacts")
def list_contacts(segment: Optional[str] = None):
    return {"results": crm.list_contacts(get_cursor, segment)}


@app.get("/contacts/{contact_id}/events")
def get_engagement(contact_id: int):
    return {"results": crm.engagement_history(get_cursor, contact_id)}


class EventRequest(BaseModel):
    event_type: str
    detail: Optional[str] = None


@app.post("/contacts/{contact_id}/events")
def add_event(contact_id: int, body: EventRequest):
    event_id = crm.log_event(get_cursor, contact_id, body.event_type, body.detail)
    return {"event_id": event_id}


class DemoScheduleRequest(BaseModel):
    contact_id: int
    proposed_date: str
    notes: str = ""


@app.post("/demos/schedule")
def schedule_demo(body: DemoScheduleRequest):
    event_id = scheduler.schedule_demo(get_cursor, body.contact_id, body.proposed_date, body.notes)
    return {"event_id": event_id}


@app.get("/segments")
def get_segments():
    return crm.segment_by_onboarding_status(get_cursor)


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
