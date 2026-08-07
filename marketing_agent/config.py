"""
Configuration for the Marketing & Outreach Agent.

READ THIS FIRST: this agent is about selling THIS land bank platform to
OTHER, prospective county customers — not about the operational land
bank data (parcels/offers/dispositions) every other agent in this repo
works with. No CRM of prospective-county contacts existed anywhere
before this (confirmed by investigation — every table in
db/migrations/0001-0007 is about operating one land bank's own
inventory). db/migrations/0009_county_outreach.sql adds the smallest
real schema for it: contacts + a timestamped event log.

Email sending reuses the same SMTP credential env vars
(EMAIL_SENDER/EMAIL_PASSWORD) pipeline.utils.alert_service.AlertService
already uses elsewhere in this repo, but marketing_agent/email.py sends
to a PER-CONTACT recipient (a prospective county's contact_email),
unlike AlertService.send_email which always sends to one fixed
EMAIL_RECIPIENT (an internal ops inbox) — genuinely different use case,
same credentials, not a duplicate implementation of SMTP auth.

SAFETY: dry_run gates the one real external-facing action this agent
takes — actually sending an email. Everything else (CRM read/writes,
segmentation, demo scheduling as a CRM event) is internal database state
and isn't gated, the same way monitor_agent/compute_agent don't gate
their own read-only analysis, only their cluster-mutating actions.
"""
import os
from dataclasses import dataclass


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
    # A contact with no outreach event in this many days is eligible for
    # an automatic follow-up during the scheduled cycle.
    followup_after_days: int
    email_sender: str | None
    email_password: str | None
    smtp_server: str
    smtp_port: int


def load_settings() -> Settings:
    return Settings(
        dry_run=_env_bool("MARKETING_AGENT_DRY_RUN", True),
        run_interval_seconds=_env_int("MARKETING_RUN_INTERVAL_SECONDS", 86400),  # daily
        followup_after_days=_env_int("MARKETING_FOLLOWUP_AFTER_DAYS", 21),
        email_sender=os.environ.get("EMAIL_SENDER") or None,
        email_password=os.environ.get("EMAIL_PASSWORD") or None,
        smtp_server=os.environ.get("SMTP_SERVER", "smtp.gmail.com"),
        smtp_port=_env_int("SMTP_PORT", 465),
    )
