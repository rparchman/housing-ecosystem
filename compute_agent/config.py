"""
Configuration for the Compute Optimization Agent.

READ THIS FIRST — investigation before writing any of compute_agent/
confirmed four real gaps, each handled the same way monitor_agent already
handles its own missing Prometheus/Loki: report "not available", don't
fake it, don't error the whole check over it.

1. No Prometheus in this cluster (same finding as monitor_agent/config.py)
   — "analyze CPU/memory usage" has no live data source until one is
   deployed. PROMETHEUS_URL is optional here too, and reuses the exact
   same env var name monitor_agent uses, since it's the same prospective
   Prometheus instance for the same cluster, not a second one.
2. No VerticalPodAutoscaler CRD installed anywhere (checked: no
   `verticalpodautoscaler` reference in the whole repo, and nothing
   installs the CRD). "Apply VPA changes" is only possible once that CRD
   exists — compute_agent/scale.py checks for it live via `kubectl
   api-resources` before attempting anything, rather than assuming it.
3. No cheaper node pool exists — no nodeSelector/taint/toleration/spot
   config anywhere in the Helm chart or the underlying cloud
   infrastructure (nothing this agent can see confirms a second, cheaper
   node pool even exists to move workloads to). CHEAP_NODE_SELECTOR is
   optional and empty by default; "move workloads to cheaper nodes" is a
   no-op with a clear "not configured" status until you actually have a
   second node pool and tell this agent its label.
4. No pg_stat_statements anywhere — "detect inefficient queries" needs
   that Postgres extension enabled (`shared_preload_libraries`, requires
   a Postgres restart — not something this agent can safely do to a
   running database on its own). detect_inefficient_queries() checks
   whether the extension is actually present before querying it.

SAFETY: dry_run defaults to True, same posture as monitor_agent and for
the same reason — this agent's mutating actions (kubectl patch hpa,
kubectl patch deployment for node moves) are live, cluster-affecting
changes made on an unattended schedule, not per human request.
"""
import os
from dataclasses import dataclass
from typing import Optional


def _env_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    val = os.environ.get(name)
    if val is None:
        return default
    try:
        return int(val)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    val = os.environ.get(name)
    if val is None:
        return default
    try:
        return float(val)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    prometheus_url: Optional[str]
    dry_run: bool
    analysis_interval_seconds: int
    lookback_hours: int
    # A workload averaging below this fraction of its configured CPU/memory
    # *request* over the lookback window is flagged "over-provisioned" —
    # recommend lowering the request (direct cost saving: this is what the
    # cluster actually bills/schedules against, not the limit).
    underutilized_threshold: float
    # A workload averaging above this fraction of its configured *limit*
    # is flagged "under-provisioned" — recommend raising the limit/HPA max
    # before it gets throttled or OOMKilled.
    overutilized_threshold: float
    cheap_node_selector_key: Optional[str]
    cheap_node_selector_value: Optional[str]
    github_repo: Optional[str]
    github_token: Optional[str]
    namespace: str
    # Which Helm values file to read as the "configured" baseline for
    # requests/limits comparison (analyze.py). Each environment's
    # instance of this agent needs to compare against its OWN
    # environment's values file, not always values.yaml — set per Helm
    # deployment via the ConfigMap (see templates/configmap.yaml), same
    # idea as cicd_agent's HELM_RELEASE_PREFIX being environment-specific.
    values_file: str


# Deployments this agent will analyze/recommend for — deliberately the
# same full set monitor_agent restarts (config.RESTARTABLE_DEPLOYMENTS),
# since every one of them has real resources.requests/limits configured
# in helm/housing-ecosystem/values*.yaml (confirmed by investigation) and
# this agent reads those same files as its baseline for comparison.
MANAGED_DEPLOYMENTS: tuple[str, ...] = (
    "housing-ecosystem-api",
    "housing-ecosystem-web",
    "housing-ecosystem-scheduler",
    "housing-ecosystem-county-agent",
    "housing-ecosystem-cicd-agent",
    "housing-ecosystem-monitor-agent",
)

# Only api/web have HPAs today (helm/housing-ecosystem/templates/hpa.yaml)
# — HPA-target recommendations only make sense for these two; the others
# have no HPA object to patch.
HPA_MANAGED_DEPLOYMENTS: tuple[str, ...] = (
    "housing-ecosystem-api",
    "housing-ecosystem-web",
)


def load_settings() -> Settings:
    return Settings(
        prometheus_url=os.environ.get("PROMETHEUS_URL") or None,
        dry_run=_env_bool("COMPUTE_AGENT_DRY_RUN", True),
        analysis_interval_seconds=_env_int("COMPUTE_ANALYSIS_INTERVAL_SECONDS", 86400),  # daily
        lookback_hours=_env_int("COMPUTE_LOOKBACK_HOURS", 168),  # 7 days
        underutilized_threshold=_env_float("COMPUTE_UNDERUTILIZED_THRESHOLD", 0.3),
        overutilized_threshold=_env_float("COMPUTE_OVERUTILIZED_THRESHOLD", 0.85),
        cheap_node_selector_key=os.environ.get("CHEAP_NODE_SELECTOR_KEY") or None,
        cheap_node_selector_value=os.environ.get("CHEAP_NODE_SELECTOR_VALUE") or None,
        github_repo=os.environ.get("GITHUB_REPO") or None,
        github_token=os.environ.get("GITHUB_TOKEN") or None,
        namespace=os.environ.get("COMPUTE_NAMESPACE", "default"),
        values_file=os.environ.get("COMPUTE_VALUES_FILE", "helm/housing-ecosystem/values.yaml"),
    )
