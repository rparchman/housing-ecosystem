"""
Bundle assembly.

Produces the single JSON object the downstream video generator and posting
automation consume. Stdlib only and free of any I/O, so it can be generated
and validated anywhere - including without a browser, a database, or the app
running.

The bundle is validated before it is returned. An invalid bundle that
reaches an automated poster fails at post time, unattended, on whatever
schedule it was given; failing here costs nothing.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from . import claims
from .captions import DISPOSITION_CAPTIONS, POSTING_STRATEGY, build_captions
from .flows import Flow, get_flow
from .platforms import PLATFORMS
from .storyboard import DISPOSITION_SCRIPT, build_storyboard

BUNDLE_VERSION = "1.0"

BRANDING = {
    # Matches apps/web/tailwind.config.cjs brand-500 exactly. A promo video
    # in a different blue than the product is the kind of detail that reads
    # as sloppy to the people evaluating you.
    "primary_color": "#4DA3FF",
    "primary_dark": "#2E8AE6",
    "background_light": "#F3F4F6",
    "background_dark": "#0B1220",
    "font": "Inter Bold",
    "tone": "professional, friendly, modern",
}


def build_screenshot_plan(flow: Flow, capture_base: str = "/capture") -> list[dict[str, Any]]:
    return [
        {
            "id": step.id,
            "endpoint": f"{capture_base}?flow={flow.key}&step={step.id}",
            "description": step.description,
            "app_path": step.path,
            "wait_for": step.wait_for,
            "theme": step.theme,
            "purpose": step.purpose,
            "requires_role": flow.role,
        }
        for step in flow.steps
    ]


def build_thumbnails(beats: list) -> list[dict[str, Any]]:
    """
    Thumbnail concepts.

    Built from the beats that carry the strongest single idea rather than
    the prettiest screen: a thumbnail's job is to state the claim, and
    "approval blocked" states one that a land bank director recognises
    instantly.
    """
    by_id = {b.screenshot_id: b for b in beats}
    concepts = [
        ("Policy in action", "APPROVAL BLOCKED", "screen_05"),
        ("The audit answer", "WHO DECIDED, AND WHY", "screen_07"),
        ("Daily workload", "YOUR QUEUE, YOUR COUNTY", "screen_03"),
    ]
    return [
        {
            "title": title,
            "text_overlay": overlay,
            "background_screenshot_id": screenshot_id,
            "notes": by_id[screenshot_id].purpose if screenshot_id in by_id else "",
        }
        for title, overlay, screenshot_id in concepts
        if screenshot_id in by_id
    ]


def build_bundle(
    flow_key: str = "disposition_workflow",
    max_seconds: float = 30.0,
    capture_base: str = "/capture",
) -> dict[str, Any]:
    flow = get_flow(flow_key)
    beats, total = build_storyboard(flow, DISPOSITION_SCRIPT, max_seconds=max_seconds)
    captions = build_captions(DISPOSITION_CAPTIONS)

    # Hashtag set: niche first (they actually convert for civic content),
    # broad second. Kept short deliberately - 30 tags on a municipal post
    # reads as spam to exactly the audience being targeted.
    hashtags = [
        "#landbank", "#civictech", "#localgovernment", "#Michigan",
        "#affordablehousing", "#vacantproperty", "#housingpolicy", "#govtech",
    ]

    bundle: dict[str, Any] = {
        "bundle_version": BUNDLE_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "feature": {
            "key": flow.key,
            "label": flow.label,
            "description": flow.description,
            "audience": "Land bank directors and municipal housing staff",
            "selling_points": list(claims.VERIFIED_CLAIMS.values()),
        },
        "screenshots": build_screenshot_plan(flow, capture_base),
        "video": {
            "format": "1080x1920",
            "aspect_ratio": "9:16",
            "fps": 30,
            "duration_seconds": round(total, 2),
            "storyboard": [beat.to_dict() for beat in beats],
            # Named style, never a track title - referencing a real song is
            # how an automated pipeline acquires a copyright claim.
            "music_style": "restrained corporate underscore, mid-tempo, no vocals",
            "music_licensing_note": (
                "Use a licensed library track matching this description. Do NOT "
                "reference or source commercial music by name."
            ),
            "transition_style": "smooth fade, 250ms",
            "caption_burn_in": True,
            "safe_area_note": (
                "Keep overlay text within the middle 80% vertically: platform UI "
                "covers roughly the top 12% and bottom 20% of a 1080x1920 frame."
            ),
            "branding": BRANDING,
        },
        "captions": {k: v for k, v in captions.items()},
        "hashtags": hashtags,
        "posting_strategy": POSTING_STRATEGY,
        "thumbnails": build_thumbnails(beats),
        "platform_constraints": {
            key: {
                "caption_max": spec.caption_max,
                "hashtag_max": spec.hashtag_max,
                "video_max_seconds": spec.video_max_seconds,
                "aspect": spec.aspect,
                "notes": spec.notes,
            }
            for key, spec in PLATFORMS.items()
        },
    }

    problems = validate_bundle(bundle)
    if problems:
        raise ValueError("Bundle failed validation: " + "; ".join(problems))
    return bundle


def validate_bundle(bundle: dict[str, Any]) -> list[str]:
    """Structural problems. Empty list means it is safe to hand downstream."""
    problems: list[str] = []

    for key in ("screenshots", "video", "captions", "hashtags",
                "posting_strategy", "thumbnails"):
        if key not in bundle:
            problems.append(f"missing top-level key {key!r}")
    if problems:
        return problems

    video = bundle["video"]
    if video.get("format") != "1080x1920":
        problems.append("video.format must be 1080x1920 (vertical)")
    if video.get("duration_seconds", 0) > 30:
        problems.append(f"video is {video['duration_seconds']}s, over the 30s ceiling")
    if not video.get("storyboard"):
        problems.append("storyboard is empty")

    # Every storyboard beat must reference a screenshot that will exist.
    known = {s["id"] for s in bundle["screenshots"]}
    for beat in video.get("storyboard", []):
        if beat["screenshot_id"] not in known:
            problems.append(f"storyboard references unknown screenshot {beat['screenshot_id']!r}")

    for thumb in bundle["thumbnails"]:
        if thumb["background_screenshot_id"] not in known:
            problems.append(
                f"thumbnail references unknown screenshot {thumb['background_screenshot_id']!r}"
            )

    # Beat durations must actually sum to the stated runtime, or the
    # generator and the spec disagree about the video's length.
    summed = sum(b["duration_seconds"] for b in video["storyboard"])
    if abs(summed - video["duration_seconds"]) > 0.1:
        problems.append(
            f"duration mismatch: beats sum to {summed:.2f}s, spec says {video['duration_seconds']}s"
        )

    for platform_key, captions in bundle["captions"].items():
        if platform_key not in PLATFORMS:
            problems.append(f"caption for unknown platform {platform_key!r}")
            continue
        for variant in ("short", "medium", "long"):
            if not captions.get(variant, "").strip():
                problems.append(f"{platform_key}.{variant} is empty")

    # Copy that would embarrass us in front of a procurement officer.
    for platform_key, captions in bundle["captions"].items():
        for variant in ("short", "medium", "long"):
            for problem in claims.check_copy(captions.get(variant, "")):
                problems.append(f"{platform_key}.{variant}: {problem}")

    return problems


def to_json(bundle: dict[str, Any], indent: int = 2) -> str:
    return json.dumps(bundle, indent=indent, ensure_ascii=False)
