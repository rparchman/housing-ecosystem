"""
Compliance report generation and vulnerability tracking.

track_findings() reuses monitor_agent.actions.create_github_issue for
BOTH its dry_run gating and its title-based dedup (find_open_issue) —
the same "don't spam the tracker every cycle for the same ongoing
issue" property monitor_agent relies on, applied here per Finding
instead of per anomaly.
"""
import logging
from collections import Counter
from datetime import datetime, timezone
from typing import Optional

from monitor_agent.actions import ActionResult, create_github_issue
from risk_agent.scan import Finding

logger = logging.getLogger(__name__)

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def generate_compliance_report(findings: list[Finding]) -> str:
    """
    Plain markdown, suitable to hand to an insurer or paste into a
    tracking doc/issue — not a PDF (no fabricated letterhead/certification
    claims this agent has no authority to make; see module docstring).
    """
    generated_at = datetime.now(timezone.utc).isoformat()
    by_severity = Counter(f.severity for f in findings)
    by_check = Counter(f.check for f in findings)

    lines = [
        "# Security & Compliance Scan Report",
        "",
        f"Generated: {generated_at}",
        "",
        "This report covers static analysis of this repository's own "
        "infrastructure-as-code (Helm chart, Dockerfiles, dependency "
        "manifests) — see risk_agent/config.py for why this is scoped to "
        "the repo rather than a live cluster or network scan.",
        "",
        "## Summary",
        "",
        f"- Total findings: {len(findings)}",
        f"- High: {by_severity.get('high', 0)}",
        f"- Medium: {by_severity.get('medium', 0)}",
        f"- Low: {by_severity.get('low', 0)}",
        "",
        "## Findings by check",
        "",
    ]
    for check, count in by_check.most_common():
        lines.append(f"- **{check}**: {count} finding(s)")

    lines += ["", "## Detail", ""]
    sorted_findings = sorted(findings, key=lambda f: (_SEVERITY_ORDER.get(f.severity, 9), f.check))
    for f in sorted_findings:
        lines.append(f"- [{f.severity.upper()}] `{f.check}` — {f.target}: {f.detail}")

    if not findings:
        lines.append("No findings — all scanned checks passed.")

    return "\n".join(lines)


def track_findings(
    findings: list[Finding],
    github_repo: Optional[str],
    github_token: Optional[str],
    dry_run: bool = True,
    min_severity: str = "medium",
) -> list[ActionResult]:
    """
    Opens (or dedups against) one GitHub issue per distinct (check,
    severity) pair — not one issue per individual finding, which would
    flood the tracker with near-duplicate issues every run for, say, 20
    unpinned-dependency lines across several requirements.txt files.
    """
    if not github_repo or not github_token:
        return []

    threshold = _SEVERITY_ORDER.get(min_severity, 1)
    grouped: dict[tuple[str, str], list[Finding]] = {}
    for f in findings:
        if _SEVERITY_ORDER.get(f.severity, 9) > threshold:
            continue
        grouped.setdefault((f.check, f.severity), []).append(f)

    results = []
    for (check, severity), group in grouped.items():
        title = f"[risk-agent] {severity.upper()} — {check} ({len(group)} finding(s))"
        body = "\n".join(f"- {f.target}: {f.detail}" for f in group)
        results.append(create_github_issue(
            github_repo, github_token, title, body,
            labels=["risk-agent", f"severity:{severity}"], dry_run=dry_run,
        ))
    logger.info("track_findings: %d issue(s) processed", len(results))
    return results
