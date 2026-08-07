"""
Tests for media_agent.

Weighted toward the guards rather than the happy path, because the happy
path here produces text that a human reads before it ships, while the guards
are what stop an unattended pipeline posting something wrong: an overlong
caption that gets truncated mid-sentence, a storyboard whose narration
overruns the video, or a claim the product cannot support.

Note these tests import no third-party package. Playwright is imported
lazily inside capture_flow() precisely so the rest of the agent stays
testable without a browser.
"""
import pytest

from media_agent import claims
from media_agent.bundle import build_bundle, to_json, validate_bundle
from media_agent.captions import DISPOSITION_CAPTIONS, CaptionSet, build_captions
from media_agent.flows import FLOWS, get_flow
from media_agent.platforms import PLATFORMS, validate_caption
from media_agent.storyboard import (
    DISPOSITION_SCRIPT,
    build_storyboard,
    estimate_duration,
)


# --- bundle -----------------------------------------------------------

def test_bundle_is_valid():
    assert validate_bundle(build_bundle()) == []


def test_bundle_is_json_serialisable():
    import json

    json.loads(to_json(build_bundle()))


def test_bundle_is_vertical_and_under_thirty_seconds():
    video = build_bundle()["video"]
    assert video["format"] == "1080x1920"
    assert video["duration_seconds"] <= 30


def test_every_storyboard_beat_has_a_real_screenshot():
    """A beat pointing at a screenshot the capture plan never produces makes
    the video generator fail halfway through rendering."""
    bundle = build_bundle()
    known = {s["id"] for s in bundle["screenshots"]}
    for beat in bundle["video"]["storyboard"]:
        assert beat["screenshot_id"] in known


def test_beat_durations_sum_to_stated_duration():
    video = build_bundle()["video"]
    assert abs(sum(b["duration_seconds"] for b in video["storyboard"])
               - video["duration_seconds"]) < 0.1


def test_all_five_platforms_present():
    captions = build_bundle()["captions"]
    assert set(captions) == {"tiktok", "instagram", "youtube_shorts", "facebook", "x"}


def test_captions_are_not_the_same_text_across_platforms():
    """The tell of automated social output is one caption reposted five
    times. Different audiences, different copy."""
    shorts = [c["short"] for c in build_bundle()["captions"].values()]
    assert len(set(shorts)) == len(shorts)


def test_unknown_flow_raises():
    with pytest.raises(KeyError):
        get_flow("no_such_flow")


# --- duration ceiling -------------------------------------------------

def test_storyboard_raises_when_over_the_ceiling():
    flow = get_flow("disposition_workflow")
    with pytest.raises(ValueError, match="over the"):
        build_storyboard(flow, DISPOSITION_SCRIPT, max_seconds=5.0)


def test_longer_narration_costs_more_time():
    short = estimate_duration("Two words", "Overlay")
    long = estimate_duration(" ".join(["word"] * 40), "Overlay")
    assert long > short


def test_short_narration_still_gets_reading_time():
    """Nobody can read a new screen in half a second, however brief the
    voiceover is."""
    assert estimate_duration("Go.", "Approval blocked") >= 1.8


# --- platform rules ---------------------------------------------------

def test_x_caption_over_280_is_rejected():
    assert validate_caption("x", "a" * 281)


def test_tiktok_rejects_link_in_bio():
    problems = validate_caption("tiktok", "Great stuff, link in bio!")
    assert any("link in bio" in p for p in problems)


def test_empty_caption_is_rejected():
    assert validate_caption("instagram", "   ")


def test_hashtags_count_against_the_character_budget():
    """A caption that fits until hashtags are appended still gets truncated
    at post time, so the budget has to be checked with them included."""
    body = "a" * 270
    assert validate_caption("x", body) == []
    assert validate_caption("x", f"{body} #landbank #civictech")


def test_every_platform_caption_fits_its_own_limit():
    for key, captions in DISPOSITION_CAPTIONS.items():
        for variant in ("short", "medium", "long"):
            text = getattr(captions, variant)
            with_tags = f"{text} {' '.join(captions.hashtags)}"
            assert validate_caption(key, with_tags) == [], f"{key}.{variant}"


def test_youtube_title_within_limit():
    spec = PLATFORMS["youtube_shorts"]
    title = DISPOSITION_CAPTIONS["youtube_shorts"].title
    assert title and len(title) <= spec.title_max


# --- claim guard ------------------------------------------------------

def test_statewide_coverage_claim_is_blocked():
    """As of 2026-08-07, 58 counties have parcels but only Wayne has real
    boundary geometry. This is the claim a generator reaches for and the one
    a director would catch."""
    problems = claims.check_copy("Statewide parcel coverage for every Michigan land bank.")
    assert problems


def test_automated_approval_claim_is_blocked():
    """Approval is deliberately a human decision. Claiming automation
    misrepresents the control being sold."""
    assert claims.check_copy("Automatically approves offers in seconds.")


def test_ai_powered_claim_is_blocked():
    assert claims.check_copy("AI-powered disposition scoring.")


def test_honest_copy_passes():
    assert claims.check_copy(
        "Score an offer, record why, and keep the decision on file."
    ) == []


def test_shipped_captions_contain_no_unverified_claims():
    for key, captions in DISPOSITION_CAPTIONS.items():
        for variant in ("short", "medium", "long"):
            assert claims.check_copy(getattr(captions, variant)) == [], f"{key}.{variant}"


def test_build_captions_rejects_a_bad_claim():
    bad = dict(DISPOSITION_CAPTIONS)
    bad["x"] = CaptionSet(
        short="AI-powered statewide coverage.",
        medium="ok",
        long="ok",
    )
    with pytest.raises(claims.UnverifiedClaimError):
        build_captions(bad)


# --- flows ------------------------------------------------------------

def test_flow_steps_have_unique_ids():
    for flow in FLOWS.values():
        ids = [s.id for s in flow.steps]
        assert len(ids) == len(set(ids)), flow.key


def test_every_step_waits_on_a_selector():
    """A fixed sleep instead of an element wait is how a capture pipeline
    ships screenshots of loading spinners."""
    for flow in FLOWS.values():
        for step in flow.steps:
            assert step.wait_for.strip()
