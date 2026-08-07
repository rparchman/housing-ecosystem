"""
Mutating actions for the Compute Optimization Agent: patch a live HPA's
replica bounds, apply a VPA in recommendation-only mode (never
auto-applies VPA's mutating update modes), move a Deployment onto a
labeled cheaper node pool.

All three are live, ephemeral kubectl-level changes — none of them edit
the checked-in Helm values files. That split is deliberate and matches
how monitor_agent's restart/scale already work: a "permanent" change (a
new default request/limit, a new min/max baked into values.yaml) is a
git change that should go through cicd_agent's normal deploy path and
code review, not something an agent silently commits on your behalf. This
agent's job is to recommend that permanent change (via alert/GitHub
issue, see main.py) and, only if you've turned dry_run off, apply the
lower-stakes live adjustment in the meantime.
"""
import logging
import subprocess
from dataclasses import dataclass
from typing import Optional

from cicd_agent.k8s import wait_for_rollout

logger = logging.getLogger(__name__)


class ScaleActionError(Exception):
    pass


@dataclass
class ActionResult:
    action: str
    target: str
    success: bool
    detail: str = ""
    dry_run: bool = False


def _run_kubectl(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=timeout)


def vpa_crd_installed() -> bool:
    """
    Checks live whether the VerticalPodAutoscaler CRD actually exists in
    this cluster, rather than assuming either way — investigation
    confirmed it is NOT installed in this project's Helm chart or
    anywhere else in the repo, but that only proves this repo doesn't
    install it, not that a real cluster couldn't have it from elsewhere.
    """
    try:
        result = _run_kubectl(["get", "crd", "verticalpodautoscalers.autoscaling.k8s.io"], timeout=15)
    except (subprocess.SubprocessError, OSError) as e:
        logger.warning("could not check for VPA CRD: %s", e)
        return False
    return result.returncode == 0


def patch_hpa_bounds(
    deployment_name: str,
    min_replicas: int,
    max_replicas: int,
    namespace: str = "default",
    dry_run: bool = True,
) -> ActionResult:
    """
    Patches only minReplicas/maxReplicas on the existing HPA object
    (named "<deployment>-hpa", matching helm/housing-ecosystem/templates/
    hpa.yaml's naming) — deliberately NOT the target CPU utilization
    percentage. That's a controller-tuning parameter with more subtle
    cluster-wide behavioral effects (how aggressively it scales) and
    belongs in the reviewed values.yaml change alongside the bounds, not
    in an ephemeral live patch a human might not notice.
    """
    hpa_name = f"{deployment_name}-hpa"
    if min_replicas < 1:
        return ActionResult("patch_hpa", hpa_name, success=False, detail="refusing to set minReplicas below 1")
    if max_replicas < min_replicas:
        return ActionResult("patch_hpa", hpa_name, success=False, detail="maxReplicas must be >= minReplicas")

    if dry_run:
        logger.info("[dry_run] would patch %s: minReplicas=%d maxReplicas=%d", hpa_name, min_replicas, max_replicas)
        return ActionResult("patch_hpa", hpa_name, success=True, dry_run=True,
                             detail=f"dry_run: would set minReplicas={min_replicas} maxReplicas={max_replicas}")

    patch = f'{{"spec":{{"minReplicas":{min_replicas},"maxReplicas":{max_replicas}}}}}'
    try:
        result = _run_kubectl(["patch", "hpa", hpa_name, "--namespace", namespace, "--type", "merge", "-p", patch])
    except (subprocess.SubprocessError, OSError) as e:
        return ActionResult("patch_hpa", hpa_name, success=False, detail=f"failed to execute kubectl: {e}")

    if result.returncode != 0:
        return ActionResult("patch_hpa", hpa_name, success=False, detail=result.stderr)
    return ActionResult("patch_hpa", hpa_name, success=True, detail=f"set minReplicas={min_replicas} maxReplicas={max_replicas}")


def apply_recommendation_only_vpa(deployment_name: str, namespace: str = "default", dry_run: bool = True) -> ActionResult:
    """
    Creates (or updates) a VerticalPodAutoscaler in updateMode "Off" —
    VPA's recommendation-only mode. It computes and exposes suggested
    requests/limits but never evicts or restarts a pod to apply them.
    "Auto"/"Recreate" modes (which DO evict pods to resize them, on VPA's
    own schedule, independent of this agent's dry_run flag once created)
    are deliberately never used by this function — switching a VPA object
    to one of those modes is a decision for a human to make explicitly by
    editing the object afterward, not something written here.

    Skipped (not a failure) if the VPA CRD isn't installed — see
    vpa_crd_installed()'s docstring on why this checks live instead of
    assuming.
    """
    target = f"{deployment_name}-vpa"
    if not vpa_crd_installed():
        return ActionResult("apply_vpa", target, success=True,
                             detail="VerticalPodAutoscaler CRD is not installed in this cluster — skipping (not an error).")

    manifest = f"""apiVersion: autoscaling.k8s.io/v1
kind: VerticalPodAutoscaler
metadata:
  name: {target}
  namespace: {namespace}
spec:
  targetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: {deployment_name}
  updatePolicy:
    updateMode: "Off"
"""
    if dry_run:
        logger.info("[dry_run] would apply recommendation-only VPA for %s", deployment_name)
        return ActionResult("apply_vpa", target, success=True, dry_run=True, detail="dry_run: no VPA object created")

    try:
        result = subprocess.run(
            ["kubectl", "apply", "-f", "-"], input=manifest, capture_output=True, text=True, timeout=30,
        )
    except (subprocess.SubprocessError, OSError) as e:
        return ActionResult("apply_vpa", target, success=False, detail=f"failed to execute kubectl: {e}")

    if result.returncode != 0:
        return ActionResult("apply_vpa", target, success=False, detail=result.stderr)
    return ActionResult("apply_vpa", target, success=True, detail="VPA applied in updateMode=Off (recommendation-only)")


def move_to_cheaper_nodes(
    deployment_name: str,
    node_selector_key: Optional[str],
    node_selector_value: Optional[str],
    namespace: str = "default",
    dry_run: bool = True,
) -> ActionResult:
    """
    Patches the Deployment's pod template nodeSelector. Skipped (not a
    failure) if no cheap-node-selector is configured — investigation
    confirmed no second, cheaper node pool exists anywhere in this
    project's infrastructure today, so the honest default is "nothing to
    move to" rather than guessing at a label that might not exist.
    """
    if not (node_selector_key and node_selector_value):
        return ActionResult("move_to_cheaper_nodes", deployment_name, success=True,
                             detail="CHEAP_NODE_SELECTOR_KEY/VALUE not configured — no known cheaper node pool to move to, skipping.")

    if dry_run:
        logger.info("[dry_run] would set nodeSelector %s=%s on %s", node_selector_key, node_selector_value, deployment_name)
        return ActionResult("move_to_cheaper_nodes", deployment_name, success=True, dry_run=True,
                             detail=f"dry_run: would set nodeSelector {node_selector_key}={node_selector_value}")

    patch = f'{{"spec":{{"template":{{"spec":{{"nodeSelector":{{"{node_selector_key}":"{node_selector_value}"}}}}}}}}}}'
    try:
        result = _run_kubectl(["patch", "deployment", deployment_name, "--namespace", namespace, "--type", "merge", "-p", patch])
    except (subprocess.SubprocessError, OSError) as e:
        return ActionResult("move_to_cheaper_nodes", deployment_name, success=False, detail=f"failed to execute kubectl: {e}")

    if result.returncode != 0:
        return ActionResult("move_to_cheaper_nodes", deployment_name, success=False, detail=result.stderr)

    # A nodeSelector change only takes effect on a fresh pod, so this
    # triggers a rollout the same way a restart does (kubectl patch on
    # the pod template spec causes one automatically) — verify it
    # actually converges rather than reporting success the moment the API
    # server accepted the patch.
    rollout = wait_for_rollout(deployment_name, namespace=namespace, timeout_seconds=180)
    return ActionResult("move_to_cheaper_nodes", deployment_name, success=rollout.healthy, detail=rollout.detail)
