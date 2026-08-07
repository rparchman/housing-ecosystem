"""
Loki HTTP API client for the Monitoring & Logging Agent.

Same posture as monitor_agent/metrics.py: no Loki instance exists in this
cluster today (confirmed by investigation — no Promtail/Fluentbit
shipping config, no Loki Helm dependency), so this talks to Loki's plain
`/loki/api/v1/query_range` HTTP endpoint via `requests` and degrades
gracefully when LOKI_URL is unset or unreachable, rather than raising or
false-alarming.
"""
import logging
import time
from dataclasses import dataclass
from typing import Optional

import requests

from monitor_agent.config import LogRule

logger = logging.getLogger(__name__)


class LokiUnavailable(Exception):
    pass


@dataclass
class LogCheckResult:
    rule: LogRule
    fired: bool
    match_count: Optional[int]
    error: Optional[str] = None


def query_range_count(loki_url: str, logql: str, lookback_minutes: int, timeout: float = 10.0) -> int:
    """
    Runs a LogQL range query over the last `lookback_minutes` and returns
    the total number of matching log lines (sums entries across all
    returned streams). Expects `logql` to be a log-matching query like
    `{app="x"} |= "error"` — count_over_time wrapping is not required
    from the caller; this function counts raw matched entries itself,
    which works the same way and avoids relying on the caller getting
    Loki's metric-query step-alignment right.
    """
    now_ns = time.time_ns()
    start_ns = now_ns - (lookback_minutes * 60 * 1_000_000_000)

    try:
        resp = requests.get(
            f"{loki_url.rstrip('/')}/loki/api/v1/query_range",
            params={"query": logql, "start": start_ns, "end": now_ns, "limit": 5000},
            timeout=timeout,
        )
    except requests.RequestException as e:
        raise LokiUnavailable(f"request to Loki failed: {e}") from e

    if resp.status_code != 200:
        raise LokiUnavailable(f"Loki returned HTTP {resp.status_code}: {resp.text[:200]}")

    try:
        body = resp.json()
    except ValueError as e:
        raise LokiUnavailable(f"Loki returned non-JSON response: {e}") from e

    if body.get("status") != "success":
        raise LokiUnavailable(f"Loki query failed: {body.get('error', body)}")

    streams = body.get("data", {}).get("result", [])
    return sum(len(stream.get("values", [])) for stream in streams)


def evaluate_log_rules(loki_url: Optional[str], rules: list[LogRule]) -> list[LogCheckResult]:
    results: list[LogCheckResult] = []
    if not loki_url:
        for rule in rules:
            results.append(LogCheckResult(rule=rule, fired=False, match_count=None, error="LOKI_URL not configured"))
        return results

    for rule in rules:
        try:
            count = query_range_count(loki_url, rule.query, rule.lookback_minutes)
        except LokiUnavailable as e:
            logger.warning("log rule %s: %s", rule.name, e)
            results.append(LogCheckResult(rule=rule, fired=False, match_count=None, error=str(e)))
            continue

        fired = count >= rule.threshold
        results.append(LogCheckResult(rule=rule, fired=fired, match_count=count))

    return results
