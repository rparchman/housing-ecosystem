"""
Tests for the CI/CD Pipeline Agent (cicd_agent/).

Covers the genuinely new logic: change-type classification (cicd_agent/git.py,
the first "what kind of change is this" classifier in the repo — everything
before this either ran every check unconditionally or nothing at all), the
plain-YAML-vs-Helm-template distinction (cicd_agent/validator.py, learned the
hard way earlier in this project when a raw yaml.safe_load was first tried
against a templated file), and — the most safety-critical piece —
cicd_agent/main.py's staging-gates-production deploy logic: the confirm=true
requirement, the two distinct 412 rejection paths (no staging deploy found;
staging deployed but a different image tag), and the exact-tag-match check
(not a substring check, which would let e.g. tag "abc1" slip through against
a deployed "abc123").

Every assertion in this file was hand-verified in this sandbox before being
transcribed here, using a minimal fastapi/pydantic stub injected into
sys.modules (fastapi/pydantic aren't installable in this sandbox — no pip
registry access). The real test environment has both installed already
(pytest, fastapi, pydantic are existing project dependencies — see
requirements.txt / api/server.py), so this file imports them directly rather
than stubbing, matching this suite's existing convention (tests/conftest.py).
"""
import os

import pytest
from fastapi import HTTPException

from cicd_agent.git import ChangeSet
from cicd_agent.validator import _is_helm_template
from cicd_agent import helm as helm_module
from cicd_agent import main as cicd_main


# --- git.ChangeSet ---------------------------------------------------------

def test_changeset_touches_helm():
    assert ChangeSet(files=["helm/housing-ecosystem/values.yaml"]).touches_helm is True
    assert ChangeSet(files=["api/routes/offers.py"]).touches_helm is False


@pytest.mark.parametrize("path", [
    "api/routes/offers.py",
    "deployment/api/Dockerfile",
    "pipeline/ingestion/db_writer.py",
])
def test_changeset_touches_api(path):
    assert ChangeSet(files=[path]).touches_api is True


@pytest.mark.parametrize("path", [
    "apps/web/src/pages/Home.tsx",
    "deployment/web/Dockerfile",
])
def test_changeset_touches_web(path):
    assert ChangeSet(files=[path]).touches_web is True


@pytest.mark.parametrize("path", [
    "county_agent/main.py",
    "deployment/county-agent/Dockerfile",
])
def test_changeset_touches_county_agent(path):
    assert ChangeSet(files=[path]).touches_county_agent is True


@pytest.mark.parametrize("path", [
    "cicd_agent/helm.py",
    "deployment/cicd-agent/Dockerfile",
])
def test_changeset_touches_cicd_agent(path):
    assert ChangeSet(files=[path]).touches_cicd_agent is True


def test_changeset_touches_migrations():
    assert ChangeSet(files=["db/migrations/0007_parcel_content_hash.sql"]).touches_migrations is True


def test_changeset_is_docs_only_true_for_docs_and_readme():
    cs = ChangeSet(files=["docs/master-improvement-list.md", "README.md"])
    assert cs.is_docs_only is True


def test_changeset_is_docs_only_false_when_mixed_with_code():
    cs = ChangeSet(files=["docs/foo.md", "api/routes/offers.py"])
    assert cs.is_docs_only is False


def test_changeset_is_docs_only_false_when_empty():
    # No changed files shouldn't be reported as "docs-only" — that would
    # incorrectly skip all validation on an empty/no-op diff.
    assert ChangeSet(files=[]).is_docs_only is False


def test_changeset_docs_file_does_not_false_positive_other_categories():
    cs = ChangeSet(files=["docs/readme.md"])
    assert cs.touches_api is False
    assert cs.touches_helm is False
    assert cs.touches_web is False


# --- validator._is_helm_template -------------------------------------------

@pytest.mark.parametrize("path", [
    "helm/housing-ecosystem/templates/cicd-agent-deployment.yaml",
    "helm/housing-ecosystem/templates/secrets.yaml",
    "helm\\housing-ecosystem\\templates\\configmap.yaml",  # Windows-style separators
])
def test_is_helm_template_true_for_template_files(path):
    assert _is_helm_template(path) is True


@pytest.mark.parametrize("path", [
    "helm/housing-ecosystem/values.yaml",
    "helm/housing-ecosystem/values-prod.yaml",
    "helm/housing-ecosystem/Chart.yaml",
    "helm/housing-ecosystem/templates/NOTES.txt",  # under templates/ but not yaml
    "docker-compose.yml",
    ".github/workflows/cicd-housing-ecosystem.yml",
])
def test_is_helm_template_false_for_plain_yaml(path):
    assert _is_helm_template(path) is False


# --- main.py: staging-gates-production deploy logic ------------------------

@pytest.fixture(autouse=True)
def _cicd_agent_env(monkeypatch):
    """Deterministic token/registry for every test in this section."""
    monkeypatch.setenv("CICD_AGENT_TOKEN", "test-token-123")
    monkeypatch.setenv("REGISTRY", "ghcr.io/rparchman")
    monkeypatch.setattr(cicd_main, "_AGENT_TOKEN", "test-token-123")
    # Silence real Slack/email side effects (webhook/creds are unset in
    # tests anyway, so these already no-op, but this keeps intent explicit
    # and avoids any accidental network attempt).
    monkeypatch.setattr(cicd_main._alert, "notify", lambda *a, **kw: None)


def _deploy_req(**overrides):
    defaults = dict(environment="staging", image_tag="abc123", confirm=True, auto_rollback=True)
    defaults.update(overrides)
    return cicd_main.DeployRequest(**defaults)


def test_deploy_rejects_missing_or_wrong_token():
    req = _deploy_req()
    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token="wrong-token")
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token=None)
    assert exc.value.status_code == 401


def test_deploy_refuses_when_server_token_unset(monkeypatch):
    monkeypatch.setattr(cicd_main, "_AGENT_TOKEN", None)
    req = _deploy_req()
    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token="anything")
    assert exc.value.status_code == 500


def test_deploy_rejects_unknown_environment():
    req = _deploy_req(environment="qa")
    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token="test-token-123")
    assert exc.value.status_code == 400


def test_deploy_prod_requires_confirm_true():
    req = _deploy_req(environment="prod", confirm=False)
    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token="test-token-123")
    assert exc.value.status_code == 400
    assert "confirm=true" in exc.value.detail


def test_deploy_prod_rejects_when_no_staging_deployment_exists(monkeypatch):
    monkeypatch.setattr(helm_module, "latest_deployed_image", lambda release, namespace, key: None)
    req = _deploy_req(environment="prod")
    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token="test-token-123")
    assert exc.value.status_code == 412
    assert "deploy to staging first" in exc.value.detail


def test_deploy_prod_rejects_when_staging_tag_differs(monkeypatch):
    monkeypatch.setattr(
        helm_module, "latest_deployed_image",
        lambda release, namespace, key: "ghcr.io/rparchman/housing-api:oldtag999",
    )
    req = _deploy_req(environment="prod", image_tag="abc123")
    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token="test-token-123")
    assert exc.value.status_code == 412
    assert "does not match" in exc.value.detail


def test_deploy_prod_tag_match_is_exact_not_substring(monkeypatch):
    # Staging deployed "abc123extra" — must NOT satisfy a request for
    # "abc123". A naive `in` check would wrongly let this through.
    monkeypatch.setattr(
        helm_module, "latest_deployed_image",
        lambda release, namespace, key: "ghcr.io/rparchman/housing-api:abc123extra",
    )
    req = _deploy_req(environment="prod", image_tag="abc123")
    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token="test-token-123")
    assert exc.value.status_code == 412


def test_deploy_prod_succeeds_when_staging_tag_matches_exactly(monkeypatch):
    monkeypatch.setattr(
        helm_module, "latest_deployed_image",
        lambda release, namespace, key: "ghcr.io/rparchman/housing-api:abc123",
    )
    calls = {"upgrade": 0, "rollback": 0, "overrides": None}

    def fake_upgrade(release, values_file, image_overrides, chart_dir="helm/housing-ecosystem", namespace="default", wait_timeout="5m"):
        calls["upgrade"] += 1
        calls["overrides"] = image_overrides
        return helm_module.HelmResult("helm upgrade", True, "deployed ok", "")

    def fake_rollback(release, revision=None, namespace="default"):
        calls["rollback"] += 1
        return helm_module.HelmResult("helm rollback", True, "rolled back", "")

    monkeypatch.setattr(helm_module, "helm_upgrade", fake_upgrade)
    monkeypatch.setattr(helm_module, "helm_rollback", fake_rollback)

    req = _deploy_req(environment="prod", image_tag="abc123")
    result = cicd_main.deploy(req, x_agent_token="test-token-123")

    assert calls["upgrade"] == 1
    assert calls["rollback"] == 0
    assert result.success is True
    assert result.rolled_back is False
    assert result.release == "housing-ecosystem-prod"
    # Image references built from REGISTRY + the values-key -> image-name
    # map + the requested tag — not hand-wavy placeholders.
    assert calls["overrides"]["api.image"] == "ghcr.io/rparchman/housing-api:abc123"
    assert calls["overrides"]["cicdAgent.image"] == "ghcr.io/rparchman/cicd-agent:abc123"


def test_deploy_staging_does_not_require_confirm_or_staging_gate(monkeypatch):
    calls = {"upgrade": 0}

    def fake_upgrade(release, values_file, image_overrides, chart_dir="helm/housing-ecosystem", namespace="default", wait_timeout="5m"):
        calls["upgrade"] += 1
        return helm_module.HelmResult("helm upgrade", True, "ok", "")

    monkeypatch.setattr(helm_module, "helm_upgrade", fake_upgrade)
    # latest_deployed_image deliberately not stubbed to a value — if this
    # gate were mistakenly applied to staging too, it would raise.
    req = _deploy_req(environment="staging", confirm=False)
    result = cicd_main.deploy(req, x_agent_token="test-token-123")

    assert calls["upgrade"] == 1
    assert result.release == "housing-ecosystem-staging"


def test_deploy_failure_triggers_auto_rollback_by_default(monkeypatch):
    calls = {"rollback": 0}

    def failing_upgrade(release, values_file, image_overrides, chart_dir="helm/housing-ecosystem", namespace="default", wait_timeout="5m"):
        return helm_module.HelmResult("helm upgrade", False, "", "rollout timed out")

    def fake_rollback(release, revision=None, namespace="default"):
        calls["rollback"] += 1
        return helm_module.HelmResult("helm rollback", True, "rolled back", "")

    monkeypatch.setattr(helm_module, "helm_upgrade", failing_upgrade)
    monkeypatch.setattr(helm_module, "helm_rollback", fake_rollback)

    req = _deploy_req(environment="staging", confirm=False)
    result = cicd_main.deploy(req, x_agent_token="test-token-123")

    assert result.success is False
    assert result.rolled_back is True
    assert calls["rollback"] == 1


def test_deploy_failure_with_auto_rollback_disabled_does_not_roll_back(monkeypatch):
    calls = {"rollback": 0}

    def failing_upgrade(release, values_file, image_overrides, chart_dir="helm/housing-ecosystem", namespace="default", wait_timeout="5m"):
        return helm_module.HelmResult("helm upgrade", False, "", "rollout timed out")

    def fake_rollback(release, revision=None, namespace="default"):
        calls["rollback"] += 1
        return helm_module.HelmResult("helm rollback", True, "rolled back", "")

    monkeypatch.setattr(helm_module, "helm_upgrade", failing_upgrade)
    monkeypatch.setattr(helm_module, "helm_rollback", fake_rollback)

    req = _deploy_req(environment="staging", confirm=False, auto_rollback=False)
    result = cicd_main.deploy(req, x_agent_token="test-token-123")

    assert result.success is False
    assert result.rolled_back is False
    assert calls["rollback"] == 0


def test_deploy_refuses_when_registry_unset(monkeypatch):
    monkeypatch.delenv("REGISTRY", raising=False)
    req = _deploy_req(environment="staging", confirm=False)
    with pytest.raises(HTTPException) as exc:
        cicd_main.deploy(req, x_agent_token="test-token-123")
    assert exc.value.status_code == 500
