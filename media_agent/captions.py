"""
Platform captions, hashtags and posting strategy.

Captions are written per platform rather than one caption reformatted five
ways, because the audiences genuinely differ - and the surest sign of
automated social output is the same sentence with different hashtags
stapled on.

Everything here passes through claims.check_copy() before it is returned, so
a caption cannot ship a claim the product does not support.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .claims import assert_copy_ok
from .platforms import PLATFORMS, validate_caption

BRAND_TONE = "professional, friendly, modern"


@dataclass
class CaptionSet:
    short: str
    medium: str
    long: str
    hashtags: list[str] = field(default_factory=list)
    title: str | None = None

    def to_dict(self) -> dict:
        data = {"short": self.short, "medium": self.medium, "long": self.long,
                "hashtags": self.hashtags}
        if self.title:
            data["title"] = self.title
        return data


# Copy for the staff disposition workflow, aimed at land bank and municipal
# staff. Deliberately not consumer-hype: this audience buys on defensibility.
DISPOSITION_CAPTIONS: dict[str, CaptionSet] = {
    "tiktok": CaptionSet(
        short="How a land bank sells a vacant lot.",
        medium=(
            "Someone applies for the empty lot next door. Here's what happens on the "
            "other side of that form."
        ),
        long=(
            "Ever wonder what happens after you apply to buy a vacant lot from a land bank? "
            "An offer lands in a review queue, a staff member scores it and writes down why, "
            "and the approval is recorded with their name on it. Watch the whole thing in 20 seconds."
        ),
        hashtags=["#landbank", "#vacantlot", "#Detroit", "#Michigan", "#localgov"],
    ),
    "instagram": CaptionSet(
        short="From application to approved — on the record.",
        medium=(
            "An offer on a vacant lot goes from application to decision. Scored, justified, "
            "and permanently recorded."
        ),
        long=(
            "From application to approved.\n\n"
            "An offer arrives in the review queue. Staff see only the counties they manage. "
            "The reviewer records a score and the reasoning behind it — and if the county "
            "requires that justification, an approval simply won't go through without it.\n\n"
            "Every decision ends up on the record: who decided, when, and why.\n\n"
            "Built for Michigan land banks."
        ),
        hashtags=[
            "#landbank", "#affordablehousing", "#vacantproperty", "#Michigan",
            "#urbanplanning", "#localgovernment", "#civictech", "#housingpolicy",
        ],
    ),
    "youtube_shorts": CaptionSet(
        title="Land Bank Offer Review: Scored, Justified, Recorded",
        short="How a land bank reviews and approves a property offer.",
        medium=(
            "A walkthrough of the staff side of a land bank disposition: review queue, "
            "scoring with recorded justification, county approval rules, and the audit trail."
        ),
        long=(
            "A short walkthrough of the staff side of a land bank property disposition.\n\n"
            "0:00 Staff sign-in — every action is attributed\n"
            "0:03 Parcel inventory\n"
            "0:07 The pending offer queue, scoped by county\n"
            "0:11 Reviewing an offer in context\n"
            "0:15 County policy blocking an unjustified approval\n"
            "0:20 Scoring with written reasoning\n"
            "0:25 The recorded decision\n\n"
            "Each county sets its own programs, offer deadlines and approval rules. "
            "Staff only see the counties they've been granted. Approvals are made by "
            "people — the system's job is to make sure the reasoning is written down.\n\n"
            "Built for Michigan land banks and municipal housing teams."
        ),
        hashtags=["#landbank", "#civictech", "#localgovernment"],
    ),
    "facebook": CaptionSet(
        short="What happens after you apply for a vacant lot.",
        medium=(
            "When a resident applies to buy a vacant lot, the offer goes into a review queue, "
            "gets scored with a written justification, and the decision is recorded."
        ),
        long=(
            "What actually happens after someone applies to buy a vacant lot from the land bank?\n\n"
            "The application lands in a review queue. A staff member opens it alongside the "
            "parcel record and the applicant's details. They record a score and write down the "
            "reasoning. If the county requires that justification, an approval cannot go through "
            "without it.\n\n"
            "The result is a decision with a name, a date and a reason attached — so when a "
            "resident asks why one applicant got the lot and another didn't, there's an answer.\n\n"
            "Built for Michigan land banks."
        ),
        hashtags=["#landbank", "#Michigan"],
    ),
    "x": CaptionSet(
        short="Land bank offer review, end to end.",
        medium=(
            "Offer arrives → reviewed in county-scoped queue → scored with written "
            "justification → approved and recorded. 20 seconds."
        ),
        long=(
            "An offer on a vacant lot: reviewed in a county-scoped queue, scored with a "
            "written justification, approved, and permanently recorded. If a county requires "
            "the justification, approval won't go through without it. #landbank #civictech"
        ),
        hashtags=["#landbank", "#civictech"],
    ),
}


POSTING_STRATEGY = {
    "best_times": {
        # Municipal/civic audiences behave unlike consumer ones: engagement
        # concentrates in the working day, not late evening.
        "tiktok": "7 PM ET Tue/Thu",
        "instagram": "11 AM ET Tue-Thu",
        "youtube_shorts": "2 PM ET Wed",
        "facebook": "9 AM ET Tue-Thu",
        "x": "8 AM ET weekdays",
    },
    "frequency": "2 posts per week per platform",
    "notes": (
        "Honest channel assessment: of these five, Facebook and YouTube are the ones that "
        "reach this audience. Facebook is where county pages, municipal accounts and "
        "neighbourhood groups actually live. YouTube is the only surface here with search "
        "intent - someone typing 'land bank software' finds it later, which matters more "
        "than day-one views. TikTok and Instagram are worth running for RESIDENT-facing "
        "awareness (people who might apply for a lot), not for reaching the county staff "
        "who make purchasing decisions. Those buyers are reached at MAC and Michigan "
        "Association of Land Banks events, and on LinkedIn - none of which is in this bundle. "
        "Do not measure procurement pipeline against TikTok views."
    ),
    "sequencing": [
        "Week 1: YouTube Shorts (searchable, evergreen) + Facebook",
        "Week 2: Instagram Reels + X",
        "Week 3: TikTok resident-facing cut, retargeting the same footage",
    ],
}


def build_captions(source: dict[str, CaptionSet] | None = None) -> dict[str, dict]:
    """Validated caption package. Raises if any caption breaks a rule."""
    source = source or DISPOSITION_CAPTIONS
    problems: list[str] = []
    package: dict[str, dict] = {}

    for platform_key, captions in source.items():
        if platform_key not in PLATFORMS:
            problems.append(f"unknown platform {platform_key!r}")
            continue
        spec = PLATFORMS[platform_key]

        for variant in ("short", "medium", "long"):
            text = getattr(captions, variant)
            assert_copy_ok(text, f"{platform_key}.{variant}")
            # Hashtags are appended at post time, so validate the worst case.
            with_tags = f"{text} {' '.join(captions.hashtags)}".strip()
            problems.extend(
                f"{variant}: {p}" for p in validate_caption(platform_key, with_tags)
            )

        if captions.title and spec.title_max and len(captions.title) > spec.title_max:
            problems.append(
                f"{spec.label}: title is {len(captions.title)} chars, limit {spec.title_max}"
            )
        if len(captions.hashtags) > spec.hashtag_max:
            problems.append(f"{spec.label}: too many hashtags")

        package[platform_key] = captions.to_dict()

    if problems:
        raise ValueError("Caption package failed validation: " + "; ".join(problems))
    return package
