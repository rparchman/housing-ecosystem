"""
Proposal/contract text generation, generic form filling, and saving
generated documents as real `documents` rows.

Templates are plain Python str.format()-style ({placeholder}) strings.
This is a deliberately generic engine (config.py's module docstring,
point 2: no real per-county form templates exist in this repo), not a
Jinja2/PDF pipeline — callers supply their own template text via the
API, and get the same substitution back for any template, including the
default ones below.
"""
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

logger = logging.getLogger(__name__)

DEFAULT_PROPOSAL_TEMPLATE = """\
PROPOSAL — {program}
Parcel: {parcel_id} ({address}, {county} County)
Assessed value: ${assessed_value}
Zoning: {zoning_code}

Prepared: {generated_at}

Summary
-------
This proposal covers disposition of parcel {parcel_id} under the
{program} program. Assessed value on file is ${assessed_value}; final
offer terms are subject to Land Bank board review.
"""

DEFAULT_CONTRACT_TEMPLATE = """\
DISPOSITION CONTRACT (DRAFT) — Offer #{offer_id}
Parcel: {parcel_id} ({address}, {county} County)
Applicant: {applicant_name} <{applicant_email}>
Program: {program}
Offer amount: ${offer_amount}
Status: {status}

Prepared: {generated_at}

This draft contract is generated from offer #{offer_id} on file and
requires legal review before execution. It is not a binding agreement.
"""


class TemplateFieldError(Exception):
    pass


def fill_form(template: str, context: dict) -> str:
    try:
        return template.format(**context)
    except KeyError as e:
        raise TemplateFieldError(f"template references a field not present in context: {e}") from e


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def generate_proposal(parcel: dict, program: str, template: Optional[str] = None) -> str:
    context = {
        "parcel_id": parcel.get("id") or parcel.get("parcel_id"),
        "address": parcel.get("address") or "—",
        "county": parcel.get("county") or "—",
        "assessed_value": parcel.get("assessed_value") if parcel.get("assessed_value") is not None else "—",
        "zoning_code": parcel.get("zoning_code") or "—",
        "program": program,
        "generated_at": _now_iso(),
    }
    return fill_form(template or DEFAULT_PROPOSAL_TEMPLATE, context)


def generate_contract(offer: dict, parcel: dict, template: Optional[str] = None) -> str:
    context = {
        "offer_id": offer.get("id"),
        "parcel_id": parcel.get("id") or parcel.get("parcel_id"),
        "address": parcel.get("address") or "—",
        "county": parcel.get("county") or "—",
        "applicant_name": offer.get("applicant_name") or "—",
        "applicant_email": offer.get("applicant_email") or "—",
        "program": offer.get("program") or "—",
        "offer_amount": offer.get("offer_amount") if offer.get("offer_amount") is not None else "—",
        "status": offer.get("status") or "—",
        "generated_at": _now_iso(),
    }
    return fill_form(template or DEFAULT_CONTRACT_TEMPLATE, context)


@dataclass
class SaveResult:
    local_path: str
    document_id: Optional[int]
    success: bool
    detail: str
    dry_run: bool = False


def save_document(
    get_cursor: Callable,
    content: str,
    filename: str,
    output_dir: str,
    parcel_id: Optional[str] = None,
    offer_id: Optional[int] = None,
    dry_run: bool = True,
) -> SaveResult:
    """
    Writes `content` to `output_dir/filename` (always — non-destructive,
    additive local write) and, unless dry_run, inserts a matching
    `documents` row (type='other' — the document_type enum has no
    dedicated 'proposal'/'contract' value; see
    db/migrations/0002_full_schema.sql) pointing at that local path.
    Exactly one of parcel_id/offer_id must be given, per the real
    `documents_single_parent` CHECK constraint on that table.
    """
    if (parcel_id is None) == (offer_id is None):
        return SaveResult(
            local_path="", document_id=None, success=False,
            detail="exactly one of parcel_id or offer_id must be given (documents_single_parent constraint)",
        )

    os.makedirs(output_dir, exist_ok=True)
    local_path = os.path.join(output_dir, filename)
    with open(local_path, "w", encoding="utf-8") as f:
        f.write(content)

    if dry_run:
        logger.info("[dry_run] wrote %s locally; would insert documents row pointing at it", local_path)
        return SaveResult(local_path=local_path, document_id=None, success=True, dry_run=True,
                           detail="dry_run: local file written, no documents row inserted")

    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO documents (parcel_id, offer_id, type, filename, storage_path)
            VALUES (%(parcel_id)s, %(offer_id)s, 'other', %(filename)s, %(storage_path)s)
            RETURNING id
            """,
            {"parcel_id": parcel_id, "offer_id": offer_id, "filename": filename, "storage_path": local_path},
        )
        row = cur.fetchone()

    return SaveResult(local_path=local_path, document_id=row["id"], success=True,
                       detail=f"saved locally and recorded as documents.id={row['id']}")
