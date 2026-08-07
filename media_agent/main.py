"""
Media Automation Agent — FastAPI service.

Standalone service, same pattern as the other agents in this repo: its own
app object, not mounted into api/server.py.

Two surfaces, matching two different natures:

- On-demand endpoints. "Capture this flow", "build me a bundle for this
  feature" are human-triggered actions on a specific thing, not a background
  sweep. Nothing here runs on a timer, because promotional content should be
  produced deliberately.

- Everything is DRY BY DEFAULT. GET /bundle returns a specification and
  writes nothing. POST /capture is the only endpoint that touches the world,
  and it drives a browser against a demo environment.

Deliberately NOT included: posting to any platform. Publishing to a
production social account is a one-way action - a wrong or embarrassing post
cannot be recalled once seen, and this bundle is meant to be reviewed by a
person before anything goes out. The bundle is the deliverable; posting is
someone's explicit decision.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Query

from .bundle import build_bundle, validate_bundle
from .capture import CaptureUnavailable, capture_flow
from .config import load_settings
from .flows import FLOWS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Media Automation Agent",
    version="1.0.0",
    description="Screenshot capture, storyboard and social bundle generation.",
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/flows")
def list_flows() -> dict:
    return {
        "count": len(FLOWS),
        "flows": [
            {
                "key": flow.key,
                "label": flow.label,
                "description": flow.description,
                "requires_role": flow.role,
                "steps": len(flow.steps),
            }
            for flow in FLOWS.values()
        ],
    }


@app.get("/bundle")
def get_bundle(
    flow: str = Query("disposition_workflow"),
    max_seconds: float = Query(30.0, ge=5, le=180),
) -> dict:
    """
    The complete, validated media bundle. Writes nothing.

    A 422 here means the generated copy failed its own checks - most likely
    the storyboard exceeded its duration ceiling, or a caption contained a
    claim the product cannot support. Both are worth failing on rather than
    emitting.
    """
    try:
        return build_bundle(flow_key=flow, max_seconds=max_seconds)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/capture")
def run_capture(
    flow: str = Query("disposition_workflow"),
    step: str | None = Query(None, description="Capture a single step only"),
) -> dict:
    """Drive a browser through the flow and write PNGs. The one endpoint with side effects."""
    settings = load_settings()
    try:
        results = capture_flow(flow, settings=settings, only_step=step)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except CaptureUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc

    captured = [r for r in results if r.ok]
    return {
        "flow": flow,
        "captured": len(captured),
        "failed": len(results) - len(captured),
        "output_dir": str(settings.output_dir / flow),
        "results": [r.to_dict() for r in results],
    }


@app.post("/validate")
def validate(bundle: dict) -> dict:
    """
    Check a bundle that has been edited by hand.

    The expected workflow is that someone rewrites a caption before posting;
    this endpoint is how that edit gets re-checked against platform limits
    and the claim guard instead of going out unverified.
    """
    problems = validate_bundle(bundle)
    return {"valid": not problems, "problems": problems}
