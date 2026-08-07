"""
Claim guard.

Marketing copy for a system that sells to county government is a set of
statements a procurement officer may later hold you to. This module keeps a
list of what is currently TRUE of the deployed app and refuses to emit copy
containing a claim that is not on it.

This is not pedantry. As of 2026-08-07 the database has parcels in 58
counties but real boundary geometry in exactly one, so the sentence
"statewide parcel coverage" is not defensible - and it is exactly the
sentence a caption generator produces if nobody stops it. A land bank
director who sees that claim, buys, and then zooms into their own county has
a legitimate grievance.

Update VERIFIED_CLAIMS when the underlying fact changes, not when the copy
needs it to be true.
"""
from __future__ import annotations

import re

# Claims that can be made without qualification today.
VERIFIED_CLAIMS = {
    "offer_scoring": "Offers can be scored with a recorded, timestamped justification.",
    "approval_gate": "A county can require an offer to be scored before it can be approved.",
    "audit_trail": "Every approval writes an audit record with actor, before and after state.",
    "county_isolation": "Staff only see and act on counties they have been granted.",
    "per_county_policy": "Each county configures its own programs, deadlines and approval rules.",
    "deadlines": "Every offer receives a deadline derived from county policy.",
    "public_portal": "Residents can browse available parcels and submit an application online.",
    "real_data": "Built on real land bank inventory, not sample data.",
}

# Phrases that overstate what exists. Each maps to the honest alternative,
# so the failure is actionable rather than just a rejection.
BANNED_CLAIMS: dict[str, str] = {
    r"\bstatewide (parcel )?(coverage|data|map)\b":
        "Parcels exist in 58 counties but only Wayne has real boundary geometry. "
        "Say 'land bank inventory across 58 Michigan counties' or name the county.",
    r"\ball 83 counties\b":
        "Not true. 58 counties have any parcels at all.",
    r"\bevery (michigan )?county\b":
        "Not true. Use a specific number or 'participating counties'.",
    r"\b(ai|a\.i\.|machine learning|ml)[- ]powered\b":
        "There is no model in the disposition path. Scoring is entered by staff.",
    r"\bautomat(es|ed|ically) (approv|dispos)":
        "Approval is a human decision the system records - it is deliberately not automated. "
        "Claiming otherwise misrepresents the control land banks are buying.",
    r"\bbank[- ]grade|military[- ]grade\b":
        "Unsubstantiated security claim.",
    r"\bguarantee[ds]?\b":
        "Avoid guarantees in procurement-adjacent copy.",
    r"\bcompliant with (all|every)\b":
        "Blanket compliance claims are not defensible; name the specific standard.",
    r"\breplaces? your (staff|team)\b":
        "Wrong message for a public-sector buyer and not what the product does.",
}


class UnverifiedClaimError(ValueError):
    """Raised when generated copy contains a claim we cannot stand behind."""


def check_copy(text: str) -> list[str]:
    """Problems with a piece of copy. Empty list means it is safe to publish."""
    problems: list[str] = []
    for pattern, explanation in BANNED_CLAIMS.items():
        if re.search(pattern, text, flags=re.IGNORECASE):
            match = re.search(pattern, text, flags=re.IGNORECASE)
            problems.append(f"unverified claim {match.group(0)!r}: {explanation}")
    return problems


def assert_copy_ok(text: str, where: str = "copy") -> None:
    problems = check_copy(text)
    if problems:
        raise UnverifiedClaimError(f"{where}: " + "; ".join(problems))
