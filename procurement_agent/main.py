"""
Procurement Automation Agent — FastAPI service.

Two kinds of surface, matching the two natures of the spec's features:
- On-demand endpoints (POST /rfp/parse, /forms/fill, /proposals/generate,
  /contracts/prepare) — "parse this RFP", "generate this proposal" are
  naturally human-triggered actions on a specific document/offer, not a
  background sweep.
- A daily scheduled cycle (deadline lookahead + stalled-offer follow-up)
  — genuinely background/unattended, same model as monitor_agent/
  compute_agent/storage_agent.
"""
import logging
import os
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Header, HTTPException, status
from pydantic import BaseModel

from api.db import get_cursor
from monitor_agent.actions import create_github_issue
from pipeline.utils.alert_service import AlertService
from procurement_agent import config, generator, parser, scheduler

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Procurement Automation Agent",
    version="1.0.0",
    description="Parses RFP text, generates proposal/contract drafts, fills generic form templates, and tracks offer deadlines/stalled offers. See module docstrings for the safety scope.",
)

_AGENT_TOKEN = os.environ.get("PROCUREMENT_AGENT_TOKEN")
_settings = config.load_settings()
_alert = AlertService(
    slack_webhook=os.environ.get("SLACK_WEBHOOK"),
    email_sender=os.environ.get("EMAIL_SENDER"),
    email_password=os.environ.get("EMAIL_PASSWORD"),
    email_recipient=os.environ.get("EMAIL_RECIPIENT"),
)

_last_report: Optional[dict] = None
_scheduler: Optional[BackgroundScheduler] = None


def _fetch_parcel(parcel_id: str) -> Optional[dict]:
    with get_cursor() as cur:
        cur.execute("SELECT id, county, address, zoning_code, assessed_value FROM parcels WHERE id = %(id)s",
                     {"id": parcel_id})
        return cur.fetchone()


def _fetch_offer(offer_id: int) -> Optional[dict]:
    with get_cursor() as cur:
        cur.execute(
            "SELECT id, parcel_id, applicant_name, applicant_email, program, status, offer_amount FROM offers WHERE id = %(id)s",
            {"id": offer_id},
        )
        return cur.fetchone()


def _run_cycle() -> dict:
    deadlines = scheduler.upcoming_deadlines(get_cursor, _settings.deadline_lookahead_days)
    stalled = scheduler.stalled_offers(get_cursor, _settings.stalled_offer_days)
    followups = scheduler.send_followups(stalled, _alert)

    if stalled and _settings.github_repo and _settings.github_token:
        title = f"[procurement-agent] {len(stalled)} stalled offer(s)"
        body = "\n".join(f"- offer #{o['id']} parcel {o['parcel_id']} ({o['status']} since {o['submitted_at']})" for o in stalled)
        create_github_issue(_settings.github_repo, _settings.github_token, title, body,
                             labels=["procurement-agent"], dry_run=_settings.dry_run)

    return {
        "upcoming_deadlines": [dict(d) for d in deadlines],
        "stalled_offers": [dict(o) for o in stalled],
        "followups_sent": len(followups),
    }


def _run_scheduled_cycle() -> None:
    global _last_report
    try:
        _last_report = _run_cycle()
        logger.info("procurement_agent cycle complete: %d upcoming deadlines, %d stalled",
                     len(_last_report["upcoming_deadlines"]), len(_last_report["stalled_offers"]))
    except Exception:
        logger.exception("scheduled procurement_agent cycle failed")


@app.on_event("startup")
def _start_scheduler() -> None:
    global _scheduler
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        _run_scheduled_cycle, trigger="interval",
        seconds=_settings.run_interval_seconds, id="procurement_agent_cycle",
    )
    _scheduler.start()
    logger.info("procurement_agent scheduler started: interval=%ds dry_run=%s", _settings.run_interval_seconds, _settings.dry_run)


@app.on_event("shutdown")
def _stop_scheduler() -> None:
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)


def _require_token(x_agent_token: Optional[str]) -> None:
    if not _AGENT_TOKEN:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "PROCUREMENT_AGENT_TOKEN is not set — refusing to run an unauthenticated trigger endpoint.")
    if x_agent_token != _AGENT_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Agent-Token")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/config")
def get_config():
    return {
        "dry_run": _settings.dry_run,
        "deadline_lookahead_days": _settings.deadline_lookahead_days,
        "stalled_offer_days": _settings.stalled_offer_days,
        "output_dir": _settings.output_dir,
        "run_interval_seconds": _settings.run_interval_seconds,
    }


class RFPParseRequest(BaseModel):
    text: str


@app.post("/rfp/parse")
def parse_rfp(body: RFPParseRequest):
    parsed = parser.parse_rfp_text(body.text)
    return {
        "deadline_raw": parsed.deadline_raw, "deadline_parsed": parsed.deadline_parsed,
        "budget_cap": parsed.budget_cap, "program_guess": parsed.program_guess,
        "requirements": parsed.requirements, "warnings": parsed.warnings,
    }


class FormFillRequest(BaseModel):
    template: str
    context: dict


@app.post("/forms/fill")
def fill_form(body: FormFillRequest):
    try:
        filled = generator.fill_form(body.template, body.context)
    except generator.TemplateFieldError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    return {"filled": filled}


class ProposalRequest(BaseModel):
    parcel_id: str
    program: str
    template: Optional[str] = None
    save: bool = False


@app.post("/proposals/generate")
def generate_proposal(body: ProposalRequest, x_agent_token: Optional[str] = Header(default=None)):
    parcel = _fetch_parcel(body.parcel_id)
    if parcel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"parcel {body.parcel_id} not found")

    text = generator.generate_proposal(parcel, body.program, body.template)

    save_result = None
    if body.save:
        _require_token(x_agent_token)
        result = generator.save_document(
            get_cursor, text, f"proposal_{body.parcel_id}.txt", _settings.output_dir,
            parcel_id=body.parcel_id, dry_run=_settings.dry_run,
        )
        save_result = {"local_path": result.local_path, "document_id": result.document_id,
                        "success": result.success, "detail": result.detail, "dry_run": result.dry_run}

    return {"proposal": text, "save_result": save_result}


class ContractRequest(BaseModel):
    offer_id: int
    template: Optional[str] = None
    save: bool = False


@app.post("/contracts/prepare")
def prepare_contract(body: ContractRequest, x_agent_token: Optional[str] = Header(default=None)):
    offer = _fetch_offer(body.offer_id)
    if offer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"offer {body.offer_id} not found")
    parcel = _fetch_parcel(offer["parcel_id"])
    if parcel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"parcel {offer['parcel_id']} not found for offer {body.offer_id}")

    text = generator.generate_contract(offer, parcel, body.template)

    save_result = None
    if body.save:
        _require_token(x_agent_token)
        result = generator.save_document(
            get_cursor, text, f"contract_offer_{body.offer_id}.txt", _settings.output_dir,
            offer_id=body.offer_id, dry_run=_settings.dry_run,
        )
        save_result = {"local_path": result.local_path, "document_id": result.document_id,
                        "success": result.success, "detail": result.detail, "dry_run": result.dry_run}

    return {"contract": text, "save_result": save_result}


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
