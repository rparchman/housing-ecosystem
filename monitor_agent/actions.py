"""
Mutating actions for the Monitoring & Logging Agent: restart a Deployment,
scale a Deployment, open a GitHub issue, send a webhook/email alert.

Every action below is gated by the caller (monitor_agent/orchestrator.py)
on three things before it's ever invoked for real: config.Settings.dry_run
(default True — see config.py's module docstring), a cooldown check
(monitor_agent/cooldown.py, prevents flapping), and — for scale only — the
config.SCALABLE_DEPLOYMENTS allowlist (excludes HPA-managed Deployments,
which a manual scale would just fight).

kubectl calls reuse cicd_agent.k8s.wait_for_rollout to verify a restart
actually converges, rather than re-implementing rollout-status polling a
second time in this repo.
"""
import logging
import subprocess
from dataclasses import dataclass
from typing import Optional

import requests

from cicd_agent.k8s import KubectlError, RolloutStatus, wait_for_rollout

logger = logging.getLogger(__name__)


class ActionError(Exception):
    pass


@dataclass
class ActionResult:
    action: str
    target: str
    success: bool
    detail: str = ""
    dry_run: bool = False


def restart_deployment(deployment_name: str, namespace: str = "default", dry_run: bool = True) -> ActionResult:
    if dry_run:
        logger.info("[dry_run] would restart deployment/%s in namespace %s", deployment_name, namespace)
        return ActionResult("restart", deployment_name, success=True, detail="dry_run: no action taken", dry_run=True)

    try:
        result = subprocess.run(
            ["kubectl", "rollout", "restart", f"deployment/{deployment_name}", "--namespace", namespace],
            capture_output=True, text=True, timeout=30,
        )
    except (subprocess.SubprocessError, OSError) as e:
        return ActionResult("restart", deployment_name, success=False, detail=f"failed to execute kubectl: {e}")

    if result.returncode != 0:
        return ActionResult("restart", deployment_name, success=False, detail=result.stderr)

    rollout: RolloutStatus = wait_for_rollout(deployment_name, namespace=namespace, timeout_seconds=180)
    return ActionResult("restart", deployment_name, success=rollout.healthy, detail=rollout.detail)


def scale_deployment(
    deployment_name: str,
    replicas: int,
    namespace: str = "default",
    dry_run: bool = True,
    min_replicas: int = 1,
    max_replicas: int = 4,
) -> ActionResult:
    """
    Clamps `replicas` into [min_replicas, max_replicas] before doing
    anything — a bad rule/threshold should never be able to scale a
    deployment to 0 (outage) or to an unbounded number (cost blowout),
    which is exactly the kind of mistake an unattended automated agent
    can make if nothing enforces bounds independently of the rule logic
    that decided to act.
    """
    clamped = max(min_replicas, min(max_replicas, replicas))
    note = "" if clamped == replicas else f" (requested {replicas}, clamped to bounds [{min_replicas}, {max_replicas}])"

    if dry_run:
        logger.info("[dry_run] would scale deployment/%s to %d replicas%s", deployment_name, clamped, note)
        return ActionResult("scale", deployment_name, success=True, detail=f"dry_run: would set replicas={clamped}{note}", dry_run=True)

    try:
        result = subprocess.run(
            ["kubectl", "scale", f"deployment/{deployment_name}", f"--replicas={clamped}", "--namespace", namespace],
            capture_output=True, text=True, timeout=30,
        )
    except (subprocess.SubprocessError, OSError) as e:
        return ActionResult("scale", deployment_name, success=False, detail=f"failed to execute kubectl: {e}")

    if result.returncode != 0:
        return ActionResult("scale", deployment_name, success=False, detail=result.stderr)

    return ActionResult("scale", deployment_name, success=True, detail=f"scaled to {clamped}{note}")


def _github_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}


def find_open_issue(repo: str, token: str, title: str, timeout: float = 10.0) -> Optional[dict]:
    """
    Dedup check: is there already an open issue with this exact title? An
    unattended agent re-running every check_interval_seconds must not
    open a new issue every cycle for the same ongoing anomaly — that
    would spam the repo's issue tracker into uselessness within a day at
    the default 60s interval.
    """
    try:
        resp = requests.get(
            f"https://api.github.com/search/issues",
            params={"q": f'repo:{repo} type:issue state:open in:title "{title}"'},
            headers=_github_headers(token),
            timeout=timeout,
        )
    except requests.RequestException as e:
        raise ActionError(f"GitHub issue search failed: {e}") from e

    if resp.status_code != 200:
        raise ActionError(f"GitHub issue search returned HTTP {resp.status_code}: {resp.text[:200]}")

    items = resp.json().get("items", [])
    for item in items:
        if item.get("title") == title:
            return item
    return None


def create_github_issue(
    repo: str,
    token: str,
    title: str,
    body: str,
    labels: Optional[list[str]] = None,
    dry_run: bool = True,
    timeout: float = 10.0,
) -> ActionResult:
    labels = labels or ["monitor-agent"]

    try:
        existing = find_open_issue(repo, token, title, timeout=timeout)
    except ActionError as e:
        return ActionResult("github_issue", title, success=False, detail=str(e))

    if existing is not None:
        return ActionResult(
            "github_issue", title, success=True,
            detail=f"open issue already exists: {existing.get('html_url', existing.get('number'))} — not creating a duplicate",
        )

    if dry_run:
        logger.info("[dry_run] would create GitHub issue: %s", title)
        return ActionResult("github_issue", title, success=True, detail="dry_run: no issue created", dry_run=True)

    try:
        resp = requests.post(
            f"https://api.github.com/repos/{repo}/issues",
            json={"title": title, "body": body, "labels": labels},
            headers=_github_headers(token),
            timeout=timeout,
        )
    except requests.RequestException as e:
        return ActionResult("github_issue", title, success=False, detail=f"GitHub issue creation failed: {e}")

    if resp.status_code not in (200, 201):
        return ActionResult("github_issue", title, success=False, detail=f"GitHub returned HTTP {resp.status_code}: {resp.text[:200]}")

    return ActionResult("github_issue", title, success=True, detail=resp.json().get("html_url", ""))
