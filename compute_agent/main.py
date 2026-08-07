"""
Compute Optimization Agent — FastAPI service.

SCOPE DECISION — read before extending this: resource-request/limit
recommendations (analyze.py's "lower_request"/"raise_limit" findings) are
ALWAYS alert + GitHub-issue only in this build, never auto-applied.
Patching a running container's CPU/memory request or limit requires a
container-list-aware strategic-merge patch (not the simpler map/scalar
merge patches used elsewhere in this repo's kubectl calls) and a wrong
value risks OOM-killing or throttling a real workload — and there is no
live cluster in this environment to test that patch logic against.
Recommending the exact new value for a human to apply via the normal
reviewed values.yaml -> cicd_agent deploy path is the honest scope for
this build; auto-applying resource changes is a deliberate non-goal here,
not an oversight.

What DOES run automatically (still gated by dry_run):
- A recommendation-only VerticalPodAutoscaler (updateMode "Off", never
  evicts pods) is ensured for every managed Deployment — always safe,
  since "Off" mode only computes and exposes numbers, never acts.
- If CHEAP_NODE_SELECTOR_KEY/VALUE are configured (they aren't by
  default — no second, cheaper node pool exists in this project today)
  and a Deployment is found over-provisioned, it's moved to the
  configured node pool.
HPA min/max bounds (scale.py's patch_hpa_bounds) are implemented and
available but not invoked by the automatic daily loop below — deciding
new bounds from a single day's utilization number is exactly the kind of
speculative automation this session has consistently scoped out;
wire it in deliberately later if you want it, with its own review.
"""
import logging
import os
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Header, HTTPException, status

from api.db import get_cursor
from compute_agent import analyze, config, scale
from monitor_agent.actions import create_github_issue
from pipeline.utils.alert_service import AlertService

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Compute Optimization Agent",
    version="1.0.0",
    description="Analyzes CPU/memory usage and Postgres query performance; recommends and (opt-in) applies scaling adjustments. See module docstrings for the safety scope.",
)

_AGENT_TOKEN = os.environ.get("COMPUTE_AGENT_TOKEN")
_settings = config.load_settings()
_alert = AlertService(
    slack_webhook=os.environ.get("SLACK_WEBHOOK"),
    email_sender=os.environ.get("EMAIL_SENDER"),
    email_password=os.environ.get("EMAIL_PASSWORD"),
    email_recipient=os.environ.get("EMAIL_RECIPIENT"),
)

_last_report: Optional[dict] = None
_scheduler: Optional[BackgroundScheduler] = None


def _run_analysis() -> dict:
    recommendations = []
    for deployment in config.MANAGED_DEPLOYMENTS:
        recommendations.extend(analyze.analyze_deployment(
            deployment, _settings.prometheus_url, _settings.values_file, _settings.namespace,
            _settings.lookback_hours, _settings.underutilized_threshold, _settings.overutilized_threshold,
        ))

    actionable = [r for r in recommendations if r.recommendation in ("lower_request", "raise_limit")]

    for rec in actionable:
        title = f"[compute-agent] {rec.deployment} {rec.resource} — {rec.recommendation}"
        body = rec.detail
        _alert.notify(title, body)
        if _settings.github_repo and _settings.github_token:
            create_github_issue(_settings.github_repo, _settings.github_token, title, body,
                                 labels=["compute-agent"], dry_run=_settings.dry_run)

    vpa_results = [
        scale.apply_recommendation_only_vpa(d, namespace=_settings.namespace, dry_run=_settings.dry_run)
        for d in config.MANAGED_DEPLOYMENTS
    ]

    node_move_results = []
    if _settings.cheap_node_selector_key and _settings.cheap_node_selector_value:
        overprovisioned = {r.deployment for r in recommendations if r.recommendation == "lower_request"}
        for deployment in overprovisioned:
            node_move_results.append(scale.move_to_cheaper_nodes(
                deployment, _settings.cheap_node_selector_key, _settings.cheap_node_selector_value,
                namespace=_settings.namespace, dry_run=_settings.dry_run,
            ))

    try:
        extension_available, query_stats = analyze.detect_inefficient_queries(get_cursor)
    except Exception as e:
        logger.exception("query analysis failed")
        extension_available, query_stats = False, []
        query_error = str(e)
    else:
        query_error = None

    return {
        "recommendations": [
            {
                "deployment": r.deployment, "resource": r.resource, "recommendation": r.recommendation,
                "observed_avg": r.observed_avg, "utilization_of_request": r.utilization_of_request,
                "detail": r.detail,
            }
            for r in recommendations
        ],
        "vpa": [{"target": v.target, "success": v.success, "dry_run": v.dry_run, "detail": v.detail} for v in vpa_results],
        "node_moves": [{"target": n.target, "success": n.success, "dry_run": n.dry_run, "detail": n.detail} for n in node_move_results],
        "query_analysis": {
            "pg_stat_statements_available": extension_available,
            "error": query_error,
            "top_queries": [
                {"query": q.query[:200], "calls": q.calls, "total_exec_time_ms": q.total_exec_time_ms, "mean_exec_time_ms": q.mean_exec_time_ms}
                for q in query_stats
            ],
        },
    }


def _run_scheduled_analysis() -> None:
    global _last_report
    try:
        _last_report = _run_analysis()
        logger.info("compute analysis complete: %d recommendations", len(_last_report["recommendations"]))
    except Exception:
        logger.exception("scheduled compute analysis failed")


@app.on_event("startup")
def _start_scheduler() -> None:
    global _scheduler
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        _run_scheduled_analysis, trigger="interval",
        seconds=_settings.analysis_interval_seconds, id="compute_agent_analysis",
    )
    _scheduler.start()
    logger.info("compute_agent scheduler started: interval=%ds dry_run=%s", _settings.analysis_interval_seconds, _settings.dry_run)


@app.on_event("shutdown")
def _stop_scheduler() -> None:
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)


def _require_token(x_agent_token: Optional[str]) -> None:
    if not _AGENT_TOKEN:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "COMPUTE_AGENT_TOKEN is not set — refusing to run an unauthenticated trigger endpoint.")
    if x_agent_token != _AGENT_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Agent-Token")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/config")
def get_config():
    return {
        "dry_run": _settings.dry_run,
        "prometheus_configured": _settings.prometheus_url is not None,
        "cheap_node_pool_configured": bool(_settings.cheap_node_selector_key),
        "values_file": _settings.values_file,
        "lookback_hours": _settings.lookback_hours,
        "analysis_interval_seconds": _settings.analysis_interval_seconds,
        "managed_deployments": list(config.MANAGED_DEPLOYMENTS),
        "hpa_managed_deployments": list(config.HPA_MANAGED_DEPLOYMENTS),
    }


@app.post("/run")
def trigger_run(x_agent_token: Optional[str] = Header(default=None)):
    _require_token(x_agent_token)
    global _last_report
    _last_report = _run_analysis()
    return _last_report


@app.get("/status")
@app.get("/recommendations")
def get_status():
    if _last_report is None:
        return {"message": "No analysis has completed yet."}
    return _last_report
