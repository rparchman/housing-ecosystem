"""
CI/CD Pipeline Agent — FastAPI service.

Standalone microservice (own Dockerfile/Helm Deployment + a scoped
ServiceAccount/Role, since this is the one agent in the ecosystem that
actually mutates production infrastructure), matching the same
deployable-service pattern as county_agent.

SAFETY DESIGN — read before changing anything below:

1. POST /deploy to "prod" requires confirm=true AND proof that the exact
   same image already deployed clean to staging. That second part is the
   real gate, not just a naming convention: it calls
   helm.latest_deployed_image() against the staging release and refuses
   (412) if it doesn't match the requested image_tag. A caller can't
   skip staging by just setting confirm=true.
2. helm_upgrade always runs with --wait (cicd_agent/helm.py) — the
   existing pipeline (.github/workflows/cicd-housing-ecosystem.yml)
   doesn't do this today, so it can report "deployed" even if the new
   pods never became healthy. Here, a rollout that doesn't converge
   within the timeout IS a failure, which is what triggers rollback.
3. auto_rollback defaults to True. This is the safe default, not the
   risky one — if a deploy's rollout fails, leaving the cluster in that
   failed state is worse than reverting it. It can be disabled per-call
   for cases where a human specifically wants to leave a bad rollout in
   place to debug it (rollback would erase the evidence).
4. Nothing here deploys automatically on a schedule or on every commit —
   this only acts when called, the same explicit-trigger model as
   county_agent's POST /run. "Watch git for changes" is GitHub's own
   push/PR triggers (see .github/workflows/cicd-housing-ecosystem.yml),
   which call this service's endpoints; this service does not poll git
   itself.
"""
import logging
import os
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, status
from pydantic import BaseModel

from cicd_agent import git, helm, k8s, validator
from pipeline.utils.alert_service import AlertService

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="CI/CD Pipeline Agent",
    version="1.0.0",
    description="Validates, deploys, monitors, and rolls back this ecosystem's Helm release. See module docstrings for the safety design.",
)

_AGENT_TOKEN = os.environ.get("CICD_AGENT_TOKEN")

# Reuses the same AlertService the scheduler already uses
# (scheduler/reminder_jobs.py) rather than building a second Slack/email
# client — same env vars, same interface.
_alert = AlertService(
    slack_webhook=os.environ.get("SLACK_WEBHOOK"),
    email_sender=os.environ.get("EMAIL_SENDER"),
    email_password=os.environ.get("EMAIL_PASSWORD"),
    email_recipient=os.environ.get("EMAIL_RECIPIENT"),
)

_CHART_DIR = "helm/housing-ecosystem"
_RELEASE_PREFIX = os.environ.get("HELM_RELEASE_PREFIX", "housing-ecosystem")
# values key -> image name, matching the exact naming convention already
# established in .github/workflows/cicd-housing-ecosystem.yml's
# build-and-push job and helm/housing-ecosystem/values*.yaml (e.g.
# ghcr.io/rparchman/housing-api:<sha>). REGISTRY comes from the same env
# var name the existing workflow uses as a GitHub secret, so a caller
# only needs to supply the tag, not reconstruct the full image path.
_IMAGE_NAMES = {
    "api.image": "housing-api",
    "scheduler.image": "gis-scheduler",
    "web.image": "housing-web",
    "countyAgent.image": "county-agent",
    "cicdAgent.image": "cicd-agent",
    # Added when monitor_agent was built — without this, a staging/prod
    # deploy via POST /deploy would leave monitorAgent.image pinned to
    # whatever's hardcoded in values-staging.yaml/values-prod.yaml
    # (a placeholder tag, never actually updated) even as every other
    # image rolled forward with each deploy.
    "monitorAgent.image": "monitor-agent",
    "computeAgent.image": "compute-agent",
    "storageAgent.image": "storage-agent",
    "procurementAgent.image": "procurement-agent",
    "marketingAgent.image": "marketing-agent",
    "riskAgent.image": "risk-agent",
}


def _release_and_namespace(environment: str) -> tuple[str, str, str]:
    """(release_name, namespace, values_file) for a given environment name."""
    values_file = {
        "staging": f"{_CHART_DIR}/values-staging.yaml",
        "prod": f"{_CHART_DIR}/values-prod.yaml",
    }.get(environment)
    if values_file is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown environment '{environment}' — must be 'staging' or 'prod'")
    return f"{_RELEASE_PREFIX}-{environment}", f"housing-{environment}", values_file


def _require_token(x_agent_token: Optional[str]) -> None:
    if not _AGENT_TOKEN:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "CICD_AGENT_TOKEN is not set — refusing to run an unauthenticated deploy trigger.")
    if x_agent_token != _AGENT_TOKEN:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Agent-Token")


class ValidateRequest(BaseModel):
    base_ref: str = "origin/main"
    head_ref: str = "HEAD"


class DeployRequest(BaseModel):
    environment: str  # "staging" | "prod"
    image_tag: str
    confirm: bool = False
    auto_rollback: bool = True


class DeployResult(BaseModel):
    environment: str
    release: str
    success: bool
    rolled_back: bool = False
    detail: str = ""


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/validate")
def run_validate(body: ValidateRequest):
    """
    Read-only, no auth required — safe to call on every PR. Runs plain
    YAML syntax checks on whatever changed plus helm lint + a
    helm-template dry-run against all three values files (see
    cicd_agent/validator.py for why templated files need the dry-run
    instead of a raw YAML parse).
    """
    try:
        changed = git.get_changed_files(body.base_ref, body.head_ref)
    except git.GitCommandError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))

    report = validator.run_full_validation(changed.files)
    return {
        "changed_files": changed.files,
        "touches_helm": changed.touches_helm,
        **report.summary(),
        "results": [r.__dict__ for r in report.results],
    }


def _build_image_overrides(image_tag: str) -> dict[str, str]:
    registry = os.environ.get("REGISTRY")
    if not registry:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "REGISTRY is not set on this service — cannot construct image references.",
        )
    return {key: f"{registry}/{name}:{image_tag}" for key, name in _IMAGE_NAMES.items()}


def _do_deploy(environment: str, image_tag: str, auto_rollback: bool) -> DeployResult:
    release, namespace, values_file = _release_and_namespace(environment)
    image_overrides = _build_image_overrides(image_tag)

    _alert.notify(f"Deploy started: {environment}", f"release={release} image_tag={image_tag}")

    result = helm.helm_upgrade(release, values_file, image_overrides, chart_dir=_CHART_DIR, namespace=namespace)

    if result.success:
        _alert.notify(f"Deploy succeeded: {environment}", f"release={release} image_tag={image_tag}")
        return DeployResult(environment=environment, release=release, success=True, detail=result.stdout)

    logger.error("Deploy failed for %s: %s", release, result.stderr)
    if not auto_rollback:
        _alert.notify(f"Deploy FAILED: {environment} (auto_rollback disabled)", result.stderr)
        return DeployResult(environment=environment, release=release, success=False, detail=result.stderr)

    rollback_result = helm.helm_rollback(release, namespace=namespace)
    _alert.notify(
        f"Deploy FAILED, rollback {'succeeded' if rollback_result.success else 'ALSO FAILED'}: {environment}",
        f"deploy error: {result.stderr}\nrollback output: {rollback_result.stdout or rollback_result.stderr}",
    )
    return DeployResult(
        environment=environment, release=release, success=False,
        rolled_back=rollback_result.success,
        detail=f"deploy failed: {result.stderr}; rollback {'succeeded' if rollback_result.success else 'failed: ' + rollback_result.stderr}",
    )


@app.post("/deploy", response_model=DeployResult)
def deploy(body: DeployRequest, x_agent_token: Optional[str] = Header(default=None)):
    """
    Synchronous, unlike county_agent's POST /run — deliberately so. The
    caller here is a CI pipeline step that needs the real pass/fail
    result before deciding its next action (e.g. "only allow the prod
    promotion step if the staging deploy step actually succeeded"); a
    fire-and-forget 202 would just push that same wait into a polling
    loop in the calling workflow instead of removing it. Gunicorn's
    request timeout for this service (deployment/cicd-agent/gunicorn_conf.py)
    is set generously above helm_upgrade's own internal timeout to
    accommodate this.
    """
    _require_token(x_agent_token)

    if body.environment not in ("staging", "prod"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "environment must be 'staging' or 'prod'")

    if body.environment == "prod":
        if not body.confirm:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Deploying to prod requires confirm=true")

        staging_release, staging_namespace, _ = _release_and_namespace("staging")
        staging_api_image = helm.latest_deployed_image(staging_release, staging_namespace, "api.image")
        if staging_api_image is None:
            raise HTTPException(
                status.HTTP_412_PRECONDITION_FAILED,
                f"No staging deployment found for release '{staging_release}' — deploy to staging first.",
            )
        # Exact tag match (the part after the last ':'), not a substring
        # check — "abc1" being a substring of "abc123" would otherwise
        # let a *different* build slip through the gate.
        staging_tag = staging_api_image.rsplit(":", 1)[-1]
        if staging_tag != body.image_tag:
            raise HTTPException(
                status.HTTP_412_PRECONDITION_FAILED,
                f"image_tag '{body.image_tag}' does not match what's currently deployed to staging "
                f"('{staging_tag}') — staging must run this exact build before it can go to prod.",
            )

    return _do_deploy(body.environment, body.image_tag, body.auto_rollback)


@app.get("/status/{environment}")
def get_status(environment: str):
    release, namespace, _ = _release_and_namespace(environment)
    try:
        history = helm.helm_history(release, namespace)
    except helm.HelmError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))

    pod_summaries = {}
    for app_name in ("api", "web", "scheduler"):
        try:
            pod_summaries[app_name] = k8s.get_pod_summary(f"housing-ecosystem-{app_name}", namespace)
        except k8s.KubectlError as e:
            pod_summaries[app_name] = {"error": str(e)}

    return {"environment": environment, "release": release, "history": history, "pods": pod_summaries}
