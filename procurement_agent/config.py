"""
Configuration for the Procurement Automation Agent.

READ THIS FIRST — investigation before writing procurement_agent/ found:

1. No RFP ingestion/document-upload pipeline exists (no file storage
   integration beyond `documents.storage_path` being a free-text column —
   see db/migrations/0002_full_schema.sql). parser.py therefore parses
   RFP TEXT handed to it directly (via POST /rfp/parse's request body),
   not documents pulled from anywhere — there's nowhere for it to pull
   RFP files from yet.
2. No county-specific form templates ship with this repo (confirmed: no
   template files anywhere under docs/ or elsewhere). fill_form() is a
   generic {{placeholder}} substitution engine that works against any
   plain-text template the caller supplies — it does not claim to know
   what any specific Michigan county's actual disposition forms look
   like, because nothing in this repo says what they look like.
3. "Track deadlines" reuses the real `offers.deadline_at` column
   (already exists, already consumed by scheduler/reminder_jobs.py's
   offer-deadline-reminder job — see db/migrations/0002_full_schema.sql).
   This agent's scheduler.py adds a genuinely distinct signal on top,
   rather than duplicating that job: "stalled" offers — ones sitting in
   submitted/under_review status for longer than STALLED_OFFER_DAYS,
   which is a staffing/process gap, not a deadline.

SAFETY: dry_run gates the one real mutating action this agent takes on
its own — inserting a `documents` row when a generated proposal/contract
is saved (generator.py:save_document). Generating the document text
itself and parsing RFP text are read-only/pure functions, not gated.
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
    deadline_lookahead_days: int
    stalled_offer_days: int
    # Local directory generated proposal/contract documents are written
    # to — same non-persistent-volume disclosure as storage_agent's
    # archive_dir (see storage_agent/main.py's module docstring); a real
    # PVC for this is a deliberate follow-up, not assumed here.
    output_dir: str
    github_repo: Optional[str]
    github_token: Optional[str]


def load_settings() -> Settings:
    return Settings(
        dry_run=_env_bool("PROCUREMENT_AGENT_DRY_RUN", True),
        run_interval_seconds=_env_int("PROCUREMENT_RUN_INTERVAL_SECONDS", 86400),  # daily
        deadline_lookahead_days=_env_int("PROCUREMENT_DEADLINE_LOOKAHEAD_DAYS", 7),
        stalled_offer_days=_env_int("PROCUREMENT_STALLED_OFFER_DAYS", 14),
        output_dir=os.environ.get("PROCUREMENT_OUTPUT_DIR", "/app/data/documents"),
        github_repo=os.environ.get("GITHUB_REPO") or None,
        github_token=os.environ.get("GITHUB_TOKEN") or None,
    )
