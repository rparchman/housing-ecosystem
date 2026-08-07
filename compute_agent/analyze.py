"""
Analysis for the Compute Optimization Agent: CPU/memory usage vs.
configured requests/limits, and Postgres query-inefficiency detection.

Reuses monitor_agent.metrics.query_instant for talking to Prometheus
rather than writing a third HTTP client for the same API this session
(county_agent doesn't need one; monitor_agent already built the generic
one) — same graceful "not configured"/"unreachable" handling applies
here, inherited from that module rather than reimplemented.
"""
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

from monitor_agent.metrics import PrometheusUnavailable, query_instant

logger = logging.getLogger(__name__)

# Deployment name -> Helm values.yaml top-level key. Matches the exact
# naming convention cicd_agent/main.py's _IMAGE_NAMES already established
# for the same set of services.
_VALUES_KEYS = {
    "housing-ecosystem-api": "api",
    "housing-ecosystem-web": "web",
    "housing-ecosystem-scheduler": "scheduler",
    "housing-ecosystem-county-agent": "countyAgent",
    "housing-ecosystem-cicd-agent": "cicdAgent",
    "housing-ecosystem-monitor-agent": "monitorAgent",
}

# Prometheus label used for container/pod-level metrics — cAdvisor's
# standard `container_cpu_usage_seconds_total` /
# `container_memory_working_set_bytes`, filtered by the app label this
# chart already sets on every pod (see any *-deployment.yaml template:
# `labels: {app: <name>}` / pod template labels). Documented as an
# assumption, not a verified fact, same disclosure monitor_agent/config.py
# already makes about its own default rules — there's no live Prometheus
# to confirm these label names against yet.
_CPU_QUERY = 'avg(rate(container_cpu_usage_seconds_total{{namespace="{namespace}",pod=~"{app}-.*",container!="POD"}}[{lookback}h]))'
_MEM_QUERY = 'avg(container_memory_working_set_bytes{{namespace="{namespace}",pod=~"{app}-.*",container!="POD"}})'


class ConfigReadError(Exception):
    pass


def _parse_cpu(value: str) -> float:
    """'250m' -> 0.25 (cores), '1' -> 1.0 (cores)."""
    value = str(value).strip()
    if value.endswith("m"):
        return float(value[:-1]) / 1000.0
    return float(value)


_MEM_UNITS = {"Ki": 1024, "Mi": 1024**2, "Gi": 1024**3, "K": 1000, "M": 1000**2, "G": 1000**3}


def _parse_memory(value: str) -> float:
    """'256Mi' -> bytes, '1Gi' -> bytes, '134217728' -> bytes."""
    value = str(value).strip()
    match = re.match(r"^([\d.]+)([A-Za-z]*)$", value)
    if not match:
        raise ConfigReadError(f"unparseable memory value: {value!r}")
    number, unit = match.groups()
    if not unit:
        return float(number)
    if unit not in _MEM_UNITS:
        raise ConfigReadError(f"unknown memory unit {unit!r} in {value!r}")
    return float(number) * _MEM_UNITS[unit]


@dataclass
class ConfiguredResources:
    cpu_request: float  # cores
    cpu_limit: float
    memory_request: float  # bytes
    memory_limit: float


def read_configured_resources(values_file: str, deployment_name: str) -> Optional[ConfiguredResources]:
    """
    Reads resources.requests/limits for `deployment_name` from the real
    Helm values file — the actual checked-in configuration, not a guess —
    matching how cicd_agent/helm.py and monitor_agent already treat this
    repo's Helm values as ground truth rather than re-deriving it.
    Returns None if the values file or the service's resources block
    doesn't exist (e.g. a values file that predates a newer service).
    """
    key = _VALUES_KEYS.get(deployment_name)
    if key is None:
        return None

    path = Path(values_file)
    if not path.exists():
        raise ConfigReadError(f"values file not found: {values_file}")

    data = yaml.safe_load(path.read_text()) or {}
    service = data.get(key, {})
    resources = service.get("resources")
    if not resources:
        return None

    try:
        return ConfiguredResources(
            cpu_request=_parse_cpu(resources["requests"]["cpu"]),
            cpu_limit=_parse_cpu(resources["limits"]["cpu"]),
            memory_request=_parse_memory(resources["requests"]["memory"]),
            memory_limit=_parse_memory(resources["limits"]["memory"]),
        )
    except (KeyError, ConfigReadError) as e:
        raise ConfigReadError(f"incomplete resources block for {key} in {values_file}: {e}") from e


@dataclass
class ScalingRecommendation:
    deployment: str
    resource: str  # "cpu" | "memory"
    configured_request: float
    configured_limit: float
    observed_avg: Optional[float]
    utilization_of_request: Optional[float]  # observed / configured_request
    recommendation: str  # "lower_request" | "raise_limit" | "ok" | "no_data"
    detail: str = ""


def _format_cpu(cores: float) -> str:
    return f"{round(cores * 1000)}m"


def _format_memory(bytes_val: float) -> str:
    mi = bytes_val / (1024 ** 2)
    return f"{round(mi)}Mi"


def analyze_deployment(
    deployment_name: str,
    prometheus_url: Optional[str],
    values_file: str,
    namespace: str,
    lookback_hours: int,
    underutilized_threshold: float,
    overutilized_threshold: float,
) -> list[ScalingRecommendation]:
    try:
        configured = read_configured_resources(values_file, deployment_name)
    except ConfigReadError as e:
        logger.warning("could not read configured resources for %s: %s", deployment_name, e)
        return []
    if configured is None:
        return []

    if not prometheus_url:
        return [
            ScalingRecommendation(
                deployment_name, "cpu", configured.cpu_request, configured.cpu_limit,
                None, None, "no_data", "PROMETHEUS_URL not configured — no usage data to compare against.",
            ),
            ScalingRecommendation(
                deployment_name, "memory", configured.memory_request, configured.memory_limit,
                None, None, "no_data", "PROMETHEUS_URL not configured — no usage data to compare against.",
            ),
        ]

    results = []
    app_label = deployment_name

    for resource, query_template, configured_request, configured_limit, fmt in (
        ("cpu", _CPU_QUERY, configured.cpu_request, configured.cpu_limit, _format_cpu),
        ("memory", _MEM_QUERY, configured.memory_request, configured.memory_limit, _format_memory),
    ):
        query = query_template.format(namespace=namespace, app=app_label, lookback=lookback_hours)
        try:
            observed = query_instant(prometheus_url, query)
        except PrometheusUnavailable as e:
            results.append(ScalingRecommendation(
                deployment_name, resource, configured_request, configured_limit,
                None, None, "no_data", f"Prometheus query failed: {e}",
            ))
            continue

        if observed is None:
            results.append(ScalingRecommendation(
                deployment_name, resource, configured_request, configured_limit,
                None, None, "no_data", "query returned no series — no matching metric found.",
            ))
            continue

        utilization = observed / configured_request if configured_request > 0 else None
        utilization_of_limit = observed / configured_limit if configured_limit > 0 else None

        if utilization is not None and utilization < underutilized_threshold:
            rec = "lower_request"
            detail = f"observed avg {fmt(observed)} is {utilization:.0%} of the {fmt(configured_request)} request — configured well above actual use."
        elif utilization_of_limit is not None and utilization_of_limit > overutilized_threshold:
            rec = "raise_limit"
            detail = f"observed avg {fmt(observed)} is {utilization_of_limit:.0%} of the {fmt(configured_limit)} limit — at risk of throttling/OOM."
        else:
            rec = "ok"
            detail = f"observed avg {fmt(observed)} is within a reasonable range of the configured {fmt(configured_request)} request / {fmt(configured_limit)} limit."

        results.append(ScalingRecommendation(
            deployment_name, resource, configured_request, configured_limit,
            observed, utilization, rec, detail,
        ))

    return results


@dataclass
class QueryStat:
    query: str
    calls: int
    total_exec_time_ms: float
    mean_exec_time_ms: float
    rows: int


def detect_inefficient_queries(get_cursor, limit: int = 20) -> tuple[bool, list[QueryStat]]:
    """
    Returns (extension_available, stats). `get_cursor` is api.db.get_cursor
    (passed in rather than imported directly, so this module doesn't force
    a DATABASE_URL to be configured just to import it — matches how
    county_agent/db.py takes the same approach of depending on api.db's
    pool rather than opening a second one).

    pg_stat_statements is NOT installed in this database today (confirmed
    by investigation) — this checks live rather than assuming either way,
    and returns extension_available=False with an empty list rather than
    raising, so a fresh cluster without the extension doesn't break the
    whole analysis run over one missing feature.
    """
    with get_cursor() as cur:
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = %(name)s", {"name": "pg_stat_statements"})
        if cur.fetchone() is None:
            return False, []

        cur.execute(
            """
            SELECT query, calls, total_exec_time, mean_exec_time, rows
            FROM pg_stat_statements
            ORDER BY total_exec_time DESC
            LIMIT %(limit)s
            """,
            {"limit": limit},
        )
        rows = cur.fetchall()

    stats = [
        QueryStat(
            query=r["query"],
            calls=r["calls"],
            total_exec_time_ms=r["total_exec_time"],
            mean_exec_time_ms=r["mean_exec_time"],
            rows=r["rows"],
        )
        for r in rows
    ]
    return True, stats
