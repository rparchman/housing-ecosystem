"""
kubectl subprocess wrapper for the CI/CD Pipeline Agent.

helm_upgrade/helm_rollback in cicd_agent/helm.py already use --wait,
which blocks on the whole release's rollout. What this module adds:
checking one specific Deployment's status independently — useful because
this Helm chart deploys several Deployments in one release (api,
scheduler, web, county-agent, cicd-agent itself), and --wait waits for
all of them together. get_rollout_status lets a caller check "did just
the api Deployment come up," e.g. for a more granular status report than
"the whole release either did or didn't converge."
"""
import json
import logging
import subprocess
from dataclasses import dataclass

logger = logging.getLogger(__name__)


class KubectlError(Exception):
    pass


@dataclass
class RolloutStatus:
    deployment: str
    healthy: bool
    detail: str = ""


def wait_for_rollout(deployment_name: str, namespace: str = "default", timeout_seconds: int = 180) -> RolloutStatus:
    try:
        result = subprocess.run(
            ["kubectl", "rollout", "status", f"deployment/{deployment_name}",
             "--namespace", namespace, f"--timeout={timeout_seconds}s"],
            capture_output=True, text=True, timeout=timeout_seconds + 10,
        )
    except (subprocess.SubprocessError, OSError) as e:
        return RolloutStatus(deployment_name, False, f"failed to execute kubectl: {e}")

    healthy = result.returncode == 0
    return RolloutStatus(deployment_name, healthy, result.stdout if healthy else result.stderr)


def get_pod_summary(app_label: str, namespace: str = "default") -> dict:
    """
    {"total": N, "ready": N, "not_ready": [pod names]} for pods matching
    label app=<app_label>. Read-only status check, used for reporting
    (GET /status), not for deploy/rollback decisions (wait_for_rollout,
    which is the actual pass/fail signal, covers those).
    """
    try:
        result = subprocess.run(
            ["kubectl", "get", "pods", "-l", f"app={app_label}", "--namespace", namespace, "-o", "json"],
            capture_output=True, text=True, timeout=30,
        )
    except (subprocess.SubprocessError, OSError) as e:
        raise KubectlError(f"failed to execute kubectl get pods: {e}") from e

    if result.returncode != 0:
        raise KubectlError(f"kubectl get pods failed: {result.stderr}")

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise KubectlError(f"kubectl get pods returned invalid JSON: {e}") from e

    items = data.get("items", [])
    not_ready = []
    for pod in items:
        conditions = {c["type"]: c["status"] for c in pod.get("status", {}).get("conditions", [])}
        if conditions.get("Ready") != "True":
            not_ready.append(pod.get("metadata", {}).get("name", "unknown"))

    return {"total": len(items), "ready": len(items) - len(not_ready), "not_ready": not_ready}
