"""
County Update Automation Agent — FastAPI service.

A standalone microservice (own Dockerfile/Helm Deployment, see
deployment/county-agent/ and helm/housing-ecosystem/templates/county-agent-*.yaml),
not mounted into api/server.py's app — matches the existing pattern of
separate deployable services in this repo (api, web, scheduler each have
their own Dockerfile and Helm resources already).

Scheduling model: this does NOT start its own in-process APScheduler.
Two duplicate ones already exist and were found during investigation
(pipeline/scripts/gis_maintenance.py and gis_monthly_refresh.py each run
an independent BlockingScheduler that overlaps with jobs already
registered in scheduler/scheduler_service.py) — adding a third would
repeat that same mistake. Instead, POST /run is meant to be hit by a
Kubernetes CronJob (helm/housing-ecosystem/templates/county-agent-cronjob.yaml)
or, for local/dev use, curl/a cron entry — the agent itself just needs to
answer "run now" over HTTP.
"""
import logging
import os
import time
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, status
from pydantic import BaseModel

from county_agent import config, tiles
from county_agent.orchestrator import RunResult, run as run_orchestrator

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="County Update Automation Agent",
    version="1.0.0",
    description="Ingests county GIS parcel data with delta detection; see county_agent/ module docstrings for design decisions.",
)

# Simple shared-secret gate on the only state-changing endpoint (POST /run).
# Not JWT-based like the main API (api/auth.py) — this service is meant to
# be triggered by a Kubernetes CronJob/cluster-internal caller, not a
# logged-in staff user, so there's no user session to validate against.
# A shared secret is the minimum viable control so this endpoint isn't a
# fully open, unauthenticated trigger if the service is ever reachable
# from somewhere it shouldn't be — set via the same fail-fast convention
# as JWT_SECRET/POSTGRES_PASSWORD (api/auth.py, docker-compose.yml).
_AGENT_TOKEN = os.environ.get("COUNTY_AGENT_TOKEN")


class RunRequest(BaseModel):
    source_keys: Optional[list[str]] = None


class RunAcceptedResponse(BaseModel):
    accepted: bool
    running: bool


# Last-run state, kept in process memory. Matches this agent's deployment
# model (single-replica, CronJob-triggered — see the module docstring
# above) rather than adding a persistence layer for run history that
# nothing yet needs; if run history needs to survive a pod restart later,
# this is the one spot that would change.
_last_run: Optional[RunResult] = None
_run_in_progress = False


def _execute_run(source_keys: Optional[list[str]]) -> None:
    global _last_run, _run_in_progress
    _run_in_progress = True
    try:
        _last_run = run_orchestrator(source_keys)
    finally:
        _run_in_progress = False


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/sources")
def list_sources():
    return {"sources": config.all_source_keys()}


@app.post("/run", response_model=RunAcceptedResponse, status_code=status.HTTP_202_ACCEPTED)
def trigger_run(
    body: RunRequest,
    background_tasks: BackgroundTasks,
    x_agent_token: Optional[str] = Header(default=None),
):
    if not _AGENT_TOKEN:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "COUNTY_AGENT_TOKEN is not set on the server — refusing to run an unauthenticated trigger endpoint.",
        )
    if x_agent_token != _AGENT_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Agent-Token")

    if _run_in_progress:
        return RunAcceptedResponse(accepted=False, running=True)

    # Runs in the background so the CronJob's curl (or any caller) gets an
    # immediate response instead of blocking for the full duration of
    # every source's fetch+write — a run across several ArcGIS sources
    # with retries could take minutes, well past most HTTP client/proxy
    # timeouts (including the Helm ingress's own defaults).
    background_tasks.add_task(_execute_run, body.source_keys)
    return RunAcceptedResponse(accepted=True, running=True)


@app.get("/status")
def get_status():
    if _run_in_progress:
        return {"running": True, "last_completed_run": _last_run.summary() if _last_run else None}
    if _last_run is None:
        return {"running": False, "last_completed_run": None, "message": "No run has completed yet."}
    return {
        "running": False,
        "last_completed_run": _last_run.summary(),
        "sources": [
            {
                "key": s.key,
                "county": s.county,
                "status": s.status,
                "fetched": s.fetched,
                "delta": s.delta,
                "written": s.written,
                "deleted": s.deleted,
                "duration_seconds": s.duration_seconds,
                "error": s.error,
            }
            for s in _last_run.sources
        ],
    }


@app.get("/tiles/{z}/{x}/{y}.geojson")
def get_tile(z: int, x: int, y: int, county: Optional[str] = None):
    """
    Public/read-only — same trust level as GET /parcels on the main API
    (no auth required; returns only data already public elsewhere in the
    app). See county_agent/tiles.py for what this does and does not do
    (GeoJSON tile slicing, not compiled .mbtiles vector tiles).
    """
    if not (0 <= z <= 22):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "z must be between 0 and 22")
    return tiles.generate_tile(z, x, y, county=county)
