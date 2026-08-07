"""
Named UI flows the capture service can drive.

A flow is an ordered list of steps; each step yields exactly one labeled
screenshot. Keeping them declarative (rather than as imperative Playwright
scripts scattered around) means the storyboard builder can read the same
definitions and know what shots will exist without running a browser.

`selector` is what must be present before the shot is taken. Waiting on a
real element rather than a fixed sleep is what keeps captures from
intermittently catching a spinner - the single most common way an automated
screenshot pipeline produces useless images.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Step:
    id: str
    description: str
    path: str
    # CSS selector that must be visible before capturing.
    wait_for: str
    # Optional actions performed before the shot: ('click', selector),
    # ('fill', selector, value), ('wait_ms', '400').
    actions: tuple[tuple[str, ...], ...] = ()
    # What this shot is FOR. Read by the storyboard builder.
    purpose: str = ""
    theme: str = "light"


@dataclass(frozen=True)
class Flow:
    key: str
    label: str
    # Whether the flow needs a logged-in session, and as which demo role.
    role: str | None
    steps: tuple[Step, ...]
    description: str = ""


# The staff disposition workflow. Sequenced as the story a land bank
# director actually cares about: an application arrives, someone reviews and
# justifies it, policy forces the justification, the decision is recorded.
DISPOSITION_WORKFLOW = Flow(
    key="disposition_workflow",
    label="Staff disposition workflow",
    role="director",
    description=(
        "Offer queue through scored approval, including the county policy "
        "gate that blocks an unjustified approval."
    ),
    steps=(
        Step(
            id="screen_01",
            description="Sign-in screen",
            path="/login",
            wait_for="form input[type=password]",
            purpose="establish that this is a real, access-controlled system",
        ),
        Step(
            id="screen_02",
            description="Parcel inventory with county filter applied",
            path="/parcels",
            wait_for="table tbody tr",
            purpose="show real inventory volume before any workflow claim",
        ),
        Step(
            id="screen_03",
            description="Pending offer queue for the user's county",
            path="/county",
            wait_for="table tbody tr",
            purpose="the staff daily view - what is waiting on me",
        ),
        Step(
            id="screen_04",
            description="Parcel detail with applicant offer open",
            path="/parcels",
            wait_for="[data-testid=parcel-detail-panel]",
            actions=(("click", "table tbody tr:first-child"),),
            purpose="context a reviewer sees before deciding",
        ),
        Step(
            id="screen_05",
            description="Approval blocked - county requires a recorded score",
            path="/county",
            wait_for="[role=alert]",
            purpose="THE money shot: policy visibly refusing an unjustified approval",
        ),
        Step(
            id="screen_06",
            description="Scoring an offer with written justification",
            path="/county",
            wait_for="[data-testid=score-form]",
            purpose="show the justification being recorded, not assumed",
        ),
        Step(
            id="screen_07",
            description="Approved, with audit entry visible",
            path="/county",
            wait_for="[data-testid=audit-trail]",
            purpose="close the loop - the decision is now on the record",
        ),
        Step(
            id="screen_08",
            description="Same queue in dark mode",
            path="/county",
            wait_for="table tbody tr",
            purpose="b-roll / thumbnail variety",
            theme="dark",
        ),
    ),
)

PUBLIC_PORTAL = Flow(
    key="public_portal",
    label="Public portal",
    role=None,
    description="Resident-facing browse and apply.",
    steps=(
        Step("screen_p01", "Landing page", "/", "main", purpose="first impression"),
        Step("screen_p02", "Parcel map and filters", "/parcels", ".leaflet-container",
             purpose="show inventory geographically"),
        Step("screen_p03", "Property detail", "/parcels", "[data-testid=parcel-detail-panel]",
             actions=(("click", "table tbody tr:first-child"),),
             purpose="what an applicant evaluates"),
        Step("screen_p04", "Offer form", "/parcels", "form[data-testid=offer-form]",
             purpose="the conversion moment"),
    ),
)

FLOWS: dict[str, Flow] = {
    DISPOSITION_WORKFLOW.key: DISPOSITION_WORKFLOW,
    PUBLIC_PORTAL.key: PUBLIC_PORTAL,
}


def get_flow(key: str) -> Flow:
    if key not in FLOWS:
        raise KeyError(f"Unknown flow {key!r}. Known: {sorted(FLOWS)}")
    return FLOWS[key]
