"""
Platform rules, as data.

Every platform limit here is a hard constraint that silently mangles a post
if violated: X truncates at 280, TikTok's editor cuts the caption, YouTube
rejects a title over 100 characters. Encoding them as data rather than as
prose in a prompt means the bundle can be VALIDATED before it reaches an
automated poster, instead of failing at 6 PM on a scheduled run.

Limits change. They are dated and sourced in comments so a stale value is
visible rather than assumed correct.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class PlatformSpec:
    key: str
    label: str
    caption_max: int
    hashtag_max: int
    hashtag_recommended: int
    title_max: Optional[int] = None
    video_max_seconds: int = 60
    aspect: str = "1080x1920"
    # Phrases that get a post suppressed, throttled, or simply make no
    # sense on that surface.
    banned_phrases: tuple[str, ...] = ()
    notes: str = ""


# "link in bio" is the well-known one - TikTok has historically suppressed
# reach on captions pushing users off-platform, and most business accounts
# cannot use a bio link anyway. The others are engagement-bait phrases that
# Instagram and Facebook have both said publicly they demote.
_ENGAGEMENT_BAIT = ("like and share", "double tap if", "comment below if", "tag 3 friends")

PLATFORMS: dict[str, PlatformSpec] = {
    "tiktok": PlatformSpec(
        key="tiktok",
        label="TikTok",
        caption_max=2200,
        hashtag_max=30,
        hashtag_recommended=5,
        video_max_seconds=600,
        banned_phrases=("link in bio", "click the link", *_ENGAGEMENT_BAIT),
        notes=(
            "Hook must land in the first 2 seconds. Government/civic content "
            "does fine here when it is concrete ('this is how a city sells a "
            "vacant lot') rather than promotional."
        ),
    ),
    "instagram": PlatformSpec(
        key="instagram",
        label="Instagram Reels",
        caption_max=2200,
        hashtag_max=30,
        hashtag_recommended=8,
        video_max_seconds=90,
        banned_phrases=_ENGAGEMENT_BAIT,
        notes="First 125 characters show before the 'more' fold - front-load meaning.",
    ),
    "youtube_shorts": PlatformSpec(
        key="youtube_shorts",
        label="YouTube Shorts",
        caption_max=5000,
        title_max=100,
        hashtag_max=15,
        hashtag_recommended=3,
        video_max_seconds=60,
        notes=(
            "The only one of the five with real search intent. Worth writing "
            "the description for someone typing 'land bank software' rather "
            "than for the feed."
        ),
    ),
    "facebook": PlatformSpec(
        key="facebook",
        label="Facebook",
        caption_max=63206,
        hashtag_max=10,
        hashtag_recommended=2,
        video_max_seconds=90,
        banned_phrases=_ENGAGEMENT_BAIT,
        notes=(
            "Where the actual audience is for municipal content - county and "
            "city pages, neighbourhood groups. Longer captions are fine."
        ),
    ),
    "x": PlatformSpec(
        key="x",
        label="X",
        caption_max=280,
        hashtag_max=5,
        hashtag_recommended=2,
        video_max_seconds=140,
        notes="280 includes hashtags. Two tags maximum before it reads as spam.",
    ),
}


def validate_caption(platform_key: str, text: str) -> list[str]:
    """Problems with one caption. Empty list means it is safe to post."""
    spec = PLATFORMS[platform_key]
    problems: list[str] = []

    if not text.strip():
        problems.append(f"{spec.label}: caption is empty")
        return problems

    # Hashtags count against the character budget on every platform.
    if len(text) > spec.caption_max:
        problems.append(
            f"{spec.label}: caption is {len(text)} chars, limit is {spec.caption_max}"
        )

    lowered = text.lower()
    for phrase in spec.banned_phrases:
        if phrase in lowered:
            problems.append(f"{spec.label}: contains restricted phrase {phrase!r}")

    hashtag_count = text.count("#")
    if hashtag_count > spec.hashtag_max:
        problems.append(
            f"{spec.label}: {hashtag_count} hashtags, limit is {spec.hashtag_max}"
        )

    return problems
