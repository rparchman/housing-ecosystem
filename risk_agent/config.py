"""
Configuration for the Insurance & Risk Agent.

READ THIS FIRST: "run security scans" against a LIVE cluster (container
vuln scanning, network traffic analysis, live pen-testing) needs
infrastructure that doesn't exist in this project — no Trivy/Snyk/etc.
integration, no live cluster reachable from this environment (same
constraint noted throughout this repo's other agents). What this agent
scans for real: the repo's own IaC and dependency manifests — the Helm
chart templates, Dockerfiles, and requirements.txt files that are
actually sitting in this checkout. That's a genuine, common category of
security posture (missing resource limits, containers running as root,
overly-broad RBAC, unpinned dependencies, secrets template hygiene) and
it's fully verifiable by reading files that exist, rather than a live
scan this environment has no way to actually run.

SAFETY: this agent is entirely read-only against the repo (scan.py) plus
GitHub issue creation for tracked findings (report.py, reusing
monitor_agent.actions.create_github_issue, which already dry_run-gates
and dedups by title). dry_run here only affects that GitHub issue
creation.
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


@dataclass(frozen=True)
class Settings:
    dry_run: bool
    run_interval_seconds: int
    # Root of the repo checkout inside the container — see
    # deployment/risk-agent/Dockerfile's module comment on why this
    # image bundles a much wider slice of the repo than any other agent.
    repo_root: str
    github_repo: Optional[str]
    github_token: Optional[str]


def load_settings() -> Settings:
    return Settings(
        dry_run=_env_bool("RISK_AGENT_DRY_RUN", True),
        run_interval_seconds=_env_int("RISK_RUN_INTERVAL_SECONDS", 86400),  # daily
        repo_root=os.environ.get("RISK_REPO_ROOT", "/app"),
        github_repo=os.environ.get("GITHUB_REPO") or None,
        github_token=os.environ.get("GITHUB_TOKEN") or None,
    )
