"""
Configuration for the Monitoring & Logging Agent.

IMPORTANT — read this before wiring this agent into a real environment:
investigation before writing any of monitor_agent/ confirmed there is no
Prometheus and no Loki anywhere in this cluster today (no ServiceMonitor,
no PrometheusRule, no /metrics endpoint on any service, no Loki/Promtail
config). This agent does not assume any particular metric-naming scheme
(kube-prometheus-stack, GKE managed Prometheus, and a bare Prometheus
Helm chart all label things differently) — instead PROMETHEUS_URL and
LOKI_URL are optional env vars, and rules are supplied as raw PromQL/LogQL
strings via MONITOR_RULES_JSON so you can point them at whatever you
actually deploy. Until PROMETHEUS_URL/LOKI_URL are set, the corresponding
checks are skipped (reported as "not configured"), not treated as a
failure or anomaly — a monitoring agent that pages you because its own
data source isn't installed yet is worse than useless.

SAFETY DEFAULTS — also read before changing:
- DRY_RUN defaults to True. In dry-run, detected anomalies still alert
  (webhook/GitHub issue) but restart/scale actions are logged as "would
  have done X" rather than executed. This mirrors the existing agents'
  established pattern (cicd_agent's prod gate, county_agent's shared-secret
  gate) of shipping the risky capability behind an explicit opt-in rather
  than defaulting to live.
- Scale actions are bounded per-deployment (never below 1, never above a
  configured max) and, critically, this agent should NOT scale
  `housing-ecosystem-api` or `housing-ecosystem-web` when
  autoscaling.enabled is true in the Helm values for that environment —
  those two already have a HorizontalPodAutoscaler
  (helm/housing-ecosystem/templates/hpa.yaml). A manual `kubectl scale` on
  an HPA-managed Deployment gets overwritten by the HPA controller within
  seconds anyway (fighting it, not helping), so SCALABLE_DEPLOYMENTS below
  defaults to the three Deployments that do NOT have an HPA:
  scheduler, county-agent, cicd-agent.
"""
import json
import os
from dataclasses import dataclass, field
from typing import Optional


def _env_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    val = os.environ.get(name)
    if val is None:
        return default
    try:
        return float(val)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    val = os.environ.get(name)
    if val is None:
        return default
    try:
        return int(val)
    except ValueError:
        return default


@dataclass(frozen=True)
class MetricRule:
    """
    A PromQL instant-query rule. If the query's result (first sample's
    value) is >= threshold, this rule fires.

    `deployment` is the Deployment name this rule's finding applies to,
    used to decide what a restart/scale action would target — set to None
    for rules that only inform an alert/issue, not an action.
    """
    name: str
    query: str
    threshold: float
    deployment: Optional[str] = None
    action: Optional[str] = None  # "restart" | "scale_up" | None
    description: str = ""


@dataclass(frozen=True)
class LogRule:
    """
    A LogQL range-query rule (count_over_time-style): if the number of
    matching log lines in the lookback window is >= threshold, this rule
    fires. Same `deployment`/`action` semantics as MetricRule.
    """
    name: str
    query: str
    threshold: int
    lookback_minutes: int = 5
    deployment: Optional[str] = None
    action: Optional[str] = None
    description: str = ""


# Generic, commonly-available default rules — intentionally conservative
# and written against metric/label names common to kube-state-metrics +
# a standard ingress-nginx/kubelet setup, since that's the most likely
# stack if/when Prometheus is actually deployed here. Override entirely
# via MONITOR_RULES_JSON (see load_metric_rules) once you know your real
# label scheme — don't assume these match your setup without checking.
_DEFAULT_METRIC_RULES: tuple[MetricRule, ...] = (
    MetricRule(
        name="api_5xx_rate",
        query='sum(rate(http_requests_total{job="housing-api",status=~"5.."}[5m]))',
        threshold=0.5,
        deployment="housing-ecosystem-api",
        action=None,  # 5xx spikes alert only by default; restarting on 5xx
                      # alone is a common false-positive trigger (a bad
                      # deploy needs a rollback, not a restart-loop).
        description="API 5xx error rate (req/s, 5m average) — informational alert only.",
    ),
    MetricRule(
        name="pod_restart_count",
        query='sum(increase(kube_pod_container_status_restarts_total{namespace=~"housing-.*"}[15m])) by (pod)',
        threshold=3,
        deployment=None,  # applies cluster-wide; orchestrator resolves the
                           # specific pod's owning deployment at eval time
        action=None,
        description="A pod restarted 3+ times in 15 minutes — informational alert only (avoids restart-looping something already crash-looping).",
    ),
)

_DEFAULT_LOG_RULES: tuple[LogRule, ...] = (
    LogRule(
        name="scheduler_job_failures",
        query='count_over_time({app="housing-ecosystem-scheduler"} |= "Failure" [5m])',
        threshold=1,
        lookback_minutes=5,
        deployment="housing-ecosystem-scheduler",
        action=None,
        description='Matches the exact alert-worthy strings scheduler/scheduler_service.py already prints, e.g. "Weekly Fusion Pipeline Failure".',
    ),
)


def load_metric_rules() -> list[MetricRule]:
    raw = os.environ.get("MONITOR_RULES_JSON")
    if not raw:
        return list(_DEFAULT_METRIC_RULES)
    try:
        parsed = json.loads(raw)
        return [MetricRule(**r) for r in parsed.get("metric_rules", [])] or list(_DEFAULT_METRIC_RULES)
    except (json.JSONDecodeError, TypeError) as e:
        raise ValueError(f"MONITOR_RULES_JSON is set but invalid: {e}") from e


def load_log_rules() -> list[LogRule]:
    raw = os.environ.get("MONITOR_RULES_JSON")
    if not raw:
        return list(_DEFAULT_LOG_RULES)
    try:
        parsed = json.loads(raw)
        return [LogRule(**r) for r in parsed.get("log_rules", [])] or list(_DEFAULT_LOG_RULES)
    except (json.JSONDecodeError, TypeError) as e:
        raise ValueError(f"MONITOR_RULES_JSON is set but invalid: {e}") from e


# Deployments this agent is allowed to `kubectl scale`. Deliberately
# excludes housing-ecosystem-api / housing-ecosystem-web, which already
# have HPAs when autoscaling.enabled=true — see module docstring.
SCALABLE_DEPLOYMENTS: tuple[str, ...] = (
    "housing-ecosystem-scheduler",
    "housing-ecosystem-county-agent",
    "housing-ecosystem-cicd-agent",
)

# Deployments this agent is allowed to restart. Broader than
# SCALABLE_DEPLOYMENTS on purpose — a rollout restart doesn't fight the
# HPA the way a manual scale does (HPA only cares about replica *count*,
# which a restart doesn't change), so api/web are safe to include here.
RESTARTABLE_DEPLOYMENTS: tuple[str, ...] = (
    "housing-ecosystem-api",
    "housing-ecosystem-web",
    "housing-ecosystem-scheduler",
    "housing-ecosystem-county-agent",
    "housing-ecosystem-cicd-agent",
)


@dataclass(frozen=True)
class Settings:
    prometheus_url: Optional[str]
    loki_url: Optional[str]
    dry_run: bool
    check_interval_seconds: int
    cooldown_seconds: int
    max_replicas: int
    min_replicas: int
    github_repo: Optional[str]  # "owner/name"
    github_token: Optional[str]
    namespace: str


def load_settings() -> Settings:
    return Settings(
        prometheus_url=os.environ.get("PROMETHEUS_URL") or None,
        loki_url=os.environ.get("LOKI_URL") or None,
        dry_run=_env_bool("MONITOR_AGENT_DRY_RUN", True),
        check_interval_seconds=_env_int("MONITOR_CHECK_INTERVAL_SECONDS", 60),
        cooldown_seconds=_env_int("MONITOR_ACTION_COOLDOWN_SECONDS", 900),  # 15 min
        max_replicas=_env_int("MONITOR_MAX_REPLICAS", 4),
        min_replicas=_env_int("MONITOR_MIN_REPLICAS", 1),
        github_repo=os.environ.get("GITHUB_REPO") or None,
        github_token=os.environ.get("GITHUB_TOKEN") or None,
        namespace=os.environ.get("MONITOR_NAMESPACE", "default"),
    )
