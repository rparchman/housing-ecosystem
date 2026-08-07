"""
Prometheus HTTP API client for the Monitoring & Logging Agent.

Uses the plain `/api/v1/query` HTTP endpoint via `requests` rather than a
`prometheus-api-client`/`prometheus_client` dependency — no Prometheus
client library is used anywhere else in this repo (confirmed by
investigation), and the query API is a simple GET, so adding a dependency
for it isn't worth it. `requests` is already a dependency everywhere else
(pipeline/utils/alert_service.py, county_agent, cicd_agent).

No Prometheus instance exists in this cluster as of this writing — see
monitor_agent/config.py's module docstring. Every function here is
written to degrade gracefully (return a clear "unreachable"/"not
configured" result) rather than raise, so an unconfigured or down
Prometheus doesn't crash the check loop or generate false anomaly alerts.
"""
import logging
from dataclasses import dataclass
from typing import Optional

import requests

from monitor_agent.config import MetricRule

logger = logging.getLogger(__name__)


class PrometheusUnavailable(Exception):
    """Raised only for the caller to distinguish 'unreachable' from 'no data' — not used to crash the loop."""


@dataclass
class MetricCheckResult:
    rule: MetricRule
    fired: bool
    value: Optional[float]
    error: Optional[str] = None


def query_instant(prometheus_url: str, promql: str, timeout: float = 10.0) -> Optional[float]:
    """
    Runs a PromQL instant query, returns the first result's value as a
    float, or None if the query returned no series (e.g. no matching
    metric exists — this is a valid, common outcome, not an error).
    Raises PrometheusUnavailable if the request itself fails (network
    error, non-2xx, malformed response) — that IS distinguishable from
    "query ran fine but matched nothing".
    """
    try:
        resp = requests.get(
            f"{prometheus_url.rstrip('/')}/api/v1/query",
            params={"query": promql},
            timeout=timeout,
        )
    except requests.RequestException as e:
        raise PrometheusUnavailable(f"request to Prometheus failed: {e}") from e

    if resp.status_code != 200:
        raise PrometheusUnavailable(f"Prometheus returned HTTP {resp.status_code}: {resp.text[:200]}")

    try:
        body = resp.json()
    except ValueError as e:
        raise PrometheusUnavailable(f"Prometheus returned non-JSON response: {e}") from e

    if body.get("status") != "success":
        raise PrometheusUnavailable(f"Prometheus query failed: {body.get('error', body)}")

    result = body.get("data", {}).get("result", [])
    if not result:
        return None

    # Instant query result shape: [{"metric": {...}, "value": [ts, "value_str"]}, ...]
    try:
        return float(result[0]["value"][1])
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise PrometheusUnavailable(f"unexpected Prometheus response shape: {e}") from e


def evaluate_metric_rules(prometheus_url: Optional[str], rules: list[MetricRule]) -> list[MetricCheckResult]:
    """
    Evaluates every rule against Prometheus. If prometheus_url is None
    (not configured), every rule comes back as a non-fired result with an
    explanatory error rather than being silently skipped — the caller
    (monitor_agent/orchestrator.py) surfaces this once in /status so it's
    visible that metrics checks aren't actually running, without treating
    it as an anomaly to alert on every cycle.
    """
    results: list[MetricCheckResult] = []
    if not prometheus_url:
        for rule in rules:
            results.append(MetricCheckResult(rule=rule, fired=False, value=None, error="PROMETHEUS_URL not configured"))
        return results

    for rule in rules:
        try:
            value = query_instant(prometheus_url, rule.query)
        except PrometheusUnavailable as e:
            logger.warning("metric rule %s: %s", rule.name, e)
            results.append(MetricCheckResult(rule=rule, fired=False, value=None, error=str(e)))
            continue

        fired = value is not None and value >= rule.threshold
        results.append(MetricCheckResult(rule=rule, fired=fired, value=value))

    return results
