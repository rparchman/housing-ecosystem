"""
Helm subprocess wrapper for the CI/CD Pipeline Agent.

Fills a real gap, not a duplicated one — investigation before writing
this confirmed the only existing deploy command in the repo
(.github/workflows/cicd-housing-ecosystem.yml's `helm upgrade --install`)
has no rollout wait, no health verification, and no rollback path, and
every file under ops/ that looks like it should provide promotion/
rollback logic (ops/ci/rollback.ps1, ops/scripts/promote-version.ps1,
etc.) is a 1-line placeholder stub (`Write-Host "Performing rollback..."`)
that nothing else in the repo even calls.

Deliberately NOT wrapped in county_agent.retry.retry: read-only calls
below (helm_history, helm_get_values) reuse it, but helm_upgrade and
helm_rollback do not. A transient failure mid-upgrade is not safe to
blindly retry — the cluster may be in a partially-applied state, and a
second automatic attempt could compound the problem instead of fixing
it. Those two fail loud and let the caller (cicd_agent/main.py) decide
what to do (which, for a failed upgrade, is: verify rollout, and if it
didn't come up healthy, roll back — not retry the same upgrade again).
"""
import json
import logging
import subprocess
from dataclasses import dataclass
from typing import Optional

from county_agent.retry import retry

logger = logging.getLogger(__name__)


class HelmError(Exception):
    pass


@dataclass
class HelmResult:
    command: str
    success: bool
    stdout: str = ""
    stderr: str = ""


def _run_helm(args: list[str], timeout: int = 360) -> subprocess.CompletedProcess:
    logger.info("helm %s", " ".join(args))
    try:
        return subprocess.run(["helm", *args], capture_output=True, text=True, timeout=timeout)
    except (subprocess.SubprocessError, OSError) as e:
        raise HelmError(f"failed to execute helm {' '.join(args)}: {e}") from e


def helm_upgrade(
    release: str,
    values_file: str,
    image_overrides: dict[str, str],
    chart_dir: str = "helm/housing-ecosystem",
    namespace: str = "default",
    wait_timeout: str = "5m",
) -> HelmResult:
    """
    `helm upgrade --install ... --wait --timeout <wait_timeout>` — the
    `--wait` flag is the one-line fix for the existing pipeline's biggest
    gap: without it, `helm upgrade --install` returns as soon as the API
    server accepts the new manifests, regardless of whether the new pods
    ever actually become healthy. With --wait, helm itself blocks until
    every resource in the release is ready (or the timeout expires and
    the command fails) — that failure is exactly the signal
    cicd_agent/main.py uses to decide whether to auto-rollback.
    """
    args = [
        "upgrade", "--install", release, chart_dir,
        "-f", values_file,
        "--namespace", namespace,
        "--create-namespace",
        "--wait",
        "--timeout", wait_timeout,
    ]
    for key, value in image_overrides.items():
        args += ["--set", f"{key}={value}"]

    result = _run_helm(args, timeout=420)
    success = result.returncode == 0
    if not success:
        logger.error("helm upgrade failed for release=%s: %s", release, result.stderr)
    return HelmResult("helm upgrade", success, result.stdout, result.stderr)


def helm_rollback(release: str, revision: Optional[int] = None, namespace: str = "default") -> HelmResult:
    """
    Rolls back to `revision`, or the previous revision if not given
    (Helm's own default behavior when no revision is passed). --wait
    here too, for the same reason as helm_upgrade — a rollback that
    "succeeds" but never becomes healthy isn't actually a successful
    rollback.
    """
    args = ["rollback", release]
    if revision is not None:
        args.append(str(revision))
    args += ["--namespace", namespace, "--wait"]

    result = _run_helm(args, timeout=300)
    success = result.returncode == 0
    if not success:
        logger.error("helm rollback failed for release=%s: %s", release, result.stderr)
    return HelmResult("helm rollback", success, result.stdout, result.stderr)


@retry(attempts=3, base_delay=2.0, exceptions=(HelmError,))
def helm_history(release: str, namespace: str = "default") -> list[dict]:
    """Read-only — safe to retry on transient failure, unlike upgrade/rollback."""
    result = _run_helm(["history", release, "--namespace", namespace, "-o", "json"], timeout=30)
    if result.returncode != 0:
        # "release not found" isn't transient and isn't an error the
        # caller should treat as "no history" — that's the correct
        # meaning of an empty list for a release that's never been
        # deployed yet (e.g. checking staging history before its first
        # deploy).
        if "not found" in result.stderr.lower():
            return []
        raise HelmError(f"helm history failed: {result.stderr}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise HelmError(f"helm history returned invalid JSON: {e}") from e


@retry(attempts=3, base_delay=2.0, exceptions=(HelmError,))
def helm_get_values(release: str, namespace: str = "default") -> dict:
    """Read-only — used by main.py's staging-gates-production precondition check."""
    result = _run_helm(["get", "values", release, "--namespace", namespace, "-o", "json"], timeout=30)
    if result.returncode != 0:
        if "not found" in result.stderr.lower():
            return {}
        raise HelmError(f"helm get values failed: {result.stderr}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise HelmError(f"helm get values returned invalid JSON: {e}") from e


def latest_deployed_image(release: str, namespace: str, image_key: str) -> Optional[str]:
    """
    Convenience used by the staging->production gate: what image tag is
    currently live on `release`, if any. Returns None if the release
    doesn't exist yet or the values don't include that key.
    """
    values = helm_get_values(release, namespace)
    return values.get(image_key)
