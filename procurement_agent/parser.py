"""
RFP text parsing.

Operates on raw text handed to it via the API — see config.py's module
docstring on why (no document ingestion pipeline exists for this agent
to pull RFP files from). Extraction is regex-based pattern matching for
a handful of common RFP conventions (a "Deadline:"/"Due:" line, a
"Budget:"/"Not to exceed $X" line, a disposition-program keyword), not
an ML/NLP model — real, deterministic, and honest about being pattern-
based rather than "understanding" the document.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

_DEADLINE_PATTERNS = [
    re.compile(r"(?:deadline|due date|due|submissions? due)\s*[:\-]\s*([A-Za-z0-9,\/\-\s]+?)(?:\.|\n|$)", re.IGNORECASE),
]

_BUDGET_PATTERNS = [
    re.compile(r"(?:not to exceed|budget|maximum)\D{0,15}\$\s?([\d,]+(?:\.\d{2})?)", re.IGNORECASE),
]

_DATE_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%m/%d/%Y", "%Y-%m-%d", "%B %d %Y", "%m-%d-%Y")

# Mirrors the real disposition_type enum (db/migrations/0002_full_schema.sql)
# so a parsed program guess is always a valid value the rest of the
# system (offers.program, dispositions.type) already understands.
_PROGRAM_KEYWORDS = {
    "side lot": "side_lot",
    "side_lot": "side_lot",
    "demolition": "demolition",
    "demo": "demolition",
    "request for proposal": "rfp",
    "rfp": "rfp",
    "standard sale": "standard_sale",
}


@dataclass
class ParsedRFP:
    deadline_raw: Optional[str] = None
    deadline_parsed: Optional[str] = None  # ISO date string, if parseable
    budget_cap: Optional[float] = None
    program_guess: Optional[str] = None
    requirements: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _try_parse_date(raw: str) -> Optional[str]:
    cleaned = raw.strip().strip(".,")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _extract_requirements(text: str) -> list[str]:
    """
    Pulls bullet/numbered list lines out of the text as "requirements" —
    a plain structural heuristic (lines starting with -, *, •, or N.),
    not semantic understanding of which lines are actually requirements
    versus something else formatted as a list.
    """
    requirements = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^(?:[-*•]|\d+[.)])\s+\S", stripped):
            requirements.append(re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", stripped))
    return requirements


def parse_rfp_text(text: str) -> ParsedRFP:
    result = ParsedRFP()

    for pattern in _DEADLINE_PATTERNS:
        match = pattern.search(text)
        if match:
            result.deadline_raw = match.group(1).strip()
            result.deadline_parsed = _try_parse_date(result.deadline_raw)
            if result.deadline_parsed is None:
                result.warnings.append(f"found a deadline phrase ({result.deadline_raw!r}) but could not parse it as a date")
            break
    else:
        result.warnings.append("no deadline pattern found — expected a line like 'Deadline: <date>'")

    for pattern in _BUDGET_PATTERNS:
        match = pattern.search(text)
        if match:
            result.budget_cap = float(match.group(1).replace(",", ""))
            break

    lowered = text.lower()
    for keyword, program in _PROGRAM_KEYWORDS.items():
        if keyword in lowered:
            result.program_guess = program
            break
    if result.program_guess is None:
        result.warnings.append("could not guess a disposition program from the text — none of the known keywords matched")

    result.requirements = _extract_requirements(text)
    if not result.requirements:
        result.warnings.append("no bulleted/numbered requirements list found")

    return result
