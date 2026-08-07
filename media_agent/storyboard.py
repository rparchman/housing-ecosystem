"""
Storyboard construction.

Turns a flow's steps into a timed, narrated vertical video specification.

Two things here are load-bearing and easy to get wrong:

1. PACING IS DERIVED, NOT GUESSED. Each beat's duration comes from how long
   its voiceover actually takes to say, at a measured speaking rate, with a
   floor for reading the on-screen text. A storyboard whose narration does
   not fit its shots produces a video where the voice is still talking over
   the next scene - the most common artefact of generated video.

2. TOTAL DURATION IS ENFORCED. The 30-second ceiling is a hard constraint,
   so if the beats do not fit, this raises rather than quietly producing a
   spec that a downstream generator will truncate mid-sentence.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .claims import assert_copy_ok
from .flows import Flow, Step

# Conversational voiceover lands around 2.6 words/second. Faster reads as
# rushed, which is wrong for a public-sector audience.
WORDS_PER_SECOND = 2.6

# Nobody can read an overlay and absorb a new screen in under this.
MIN_BEAT_SECONDS = 1.8

# Breath between beats.
BEAT_PADDING_SECONDS = 0.35


@dataclass
class Beat:
    screenshot_id: str
    overlay_text: str
    voiceover: str
    duration_seconds: float
    purpose: str

    def to_dict(self) -> dict:
        return {
            "screenshot_id": self.screenshot_id,
            "overlay_text": self.overlay_text,
            "voiceover": self.voiceover,
            "duration_seconds": round(self.duration_seconds, 2),
            "purpose": self.purpose,
        }


def estimate_duration(voiceover: str, overlay_text: str) -> float:
    """Seconds this beat needs. Narration time, floored by reading time."""
    words = len(voiceover.split())
    spoken = words / WORDS_PER_SECOND
    # Overlay text needs eyes-on time even when narration is short.
    overlay_words = len(overlay_text.split())
    reading = max(MIN_BEAT_SECONDS, overlay_words / 3.0)
    return max(spoken, reading) + BEAT_PADDING_SECONDS


# Narration for the disposition workflow, aimed at a land bank director
# rather than a consumer. Concrete and unexcited on purpose: the audience is
# people who evaluate software for a living and are allergic to hype.
DISPOSITION_SCRIPT: dict[str, tuple[str, str]] = {
    # screenshot_id: (overlay_text, voiceover)
    # Trimmed to roughly nine spoken words a beat. The first draft ran 38.6s
    # against a 30s ceiling; rather than raise the ceiling, the narration was
    # cut. Short lines also survive burned-in captions better, which is how
    # most of this will actually be watched - muted, in a feed.
    "screen_01": (
        "Every action has a name",
        "Staff sign in individually. Every decision has a person behind it.",
    ),
    "screen_02": (
        "Your real inventory",
        "Real land bank inventory, not a sample dataset.",
    ),
    "screen_03": (
        "Your county. Your queue.",
        "Each reviewer sees only the counties they've been granted.",
    ),
    "screen_04": (
        "Everything in one place",
        "Parcel, applicant and history together on one screen.",
    ),
    "screen_05": (
        "Approval blocked",
        "If your county requires justification, approval simply won't go through.",
    ),
    "screen_06": (
        "Score it. Say why.",
        "The reviewer records a score and the reasoning behind it.",
    ),
    "screen_07": (
        "On the record",
        "Who decided, when, and why. Ready for your next audit.",
    ),
}


def build_storyboard(
    flow: Flow,
    script: dict[str, tuple[str, str]],
    max_seconds: float = 30.0,
    include_steps: Iterable[str] | None = None,
) -> tuple[list[Beat], float]:
    """
    Beats plus total runtime.

    Raises if the result exceeds max_seconds - a spec that does not fit its
    own constraint is worse than no spec, because the failure surfaces after
    the video has been rendered.
    """
    wanted = set(include_steps) if include_steps else set(script)
    beats: list[Beat] = []

    for step in flow.steps:
        if step.id not in wanted or step.id not in script:
            continue
        overlay, voiceover = script[step.id]
        assert_copy_ok(overlay, f"overlay for {step.id}")
        assert_copy_ok(voiceover, f"voiceover for {step.id}")
        beats.append(
            Beat(
                screenshot_id=step.id,
                overlay_text=overlay,
                voiceover=voiceover,
                duration_seconds=estimate_duration(voiceover, overlay),
                purpose=step.purpose,
            )
        )

    total = sum(b.duration_seconds for b in beats)
    if total > max_seconds:
        raise ValueError(
            f"Storyboard runs {total:.1f}s, over the {max_seconds:.0f}s ceiling. "
            f"Drop a beat or shorten narration - {len(beats)} beats currently. "
            "Longest: "
            + max(beats, key=lambda b: b.duration_seconds).screenshot_id
        )
    return beats, total
