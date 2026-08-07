"""
Static security scans against this repo's own IaC and dependency
manifests. See config.py's module docstring for why this is scoped to
the repo checkout rather than a live cluster.

Helm templates are Go-template YAML, not plain YAML — `{{ .Values.x }}`
doesn't parse on its own. Rather than reimplement that lesson (already
learned and documented in cicd_agent/validator.py's module docstring),
_render_chart() reuses the exact same `helm template` rendering approach
cicd_agent.validator already uses for its own dry-run validation, then
parses the REAL rendered output as multi-document YAML.
"""
import logging
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)


@dataclass
class Finding:
    check: str
    severity: str  # 'high', 'medium', 'low'
    target: str
    detail: str


class ScanExecutionError(Exception):
    pass


def _render_chart(repo_root: str, values_file: str, chart_dir: str = "helm/housing-ecosystem") -> str:
    chart_path = os.path.join(repo_root, chart_dir)
    values_path = os.path.join(repo_root, values_file)
    try:
        result = subprocess.run(
            ["helm", "template", "risk-scan", chart_path, "-f", values_path],
            capture_output=True, text=True, timeout=60,
        )
    except (subprocess.SubprocessError, OSError) as e:
        raise ScanExecutionError(f"failed to execute helm template: {e}") from e

    if result.returncode != 0:
        raise ScanExecutionError(f"helm template failed: {result.stderr[:500]}")
    return result.stdout


def scan_deployment_hardening(repo_root: str, values_file: str = "helm/housing-ecosystem/values.yaml") -> list[Finding]:
    """
    Checks every rendered Deployment's containers for: resource
    requests/limits, a securityContext.runAsNonRoot, and a
    readiness/liveness probe. Real findings against real rendered specs
    — most Deployments in this chart DO set resources+probes (see e.g.
    compute-agent-deployment.yaml), but NONE set runAsNonRoot, which is
    a genuine, verifiable gap.
    """
    findings: list[Finding] = []
    try:
        rendered = _render_chart(repo_root, values_file)
    except ScanExecutionError as e:
        return [Finding("deployment_hardening", "medium", values_file, f"could not render chart to scan: {e}")]

    for doc in yaml.safe_load_all(rendered):
        if not doc or doc.get("kind") != "Deployment":
            continue
        name = doc.get("metadata", {}).get("name", "unknown")
        containers = doc.get("spec", {}).get("template", {}).get("spec", {}).get("containers", [])
        for container in containers:
            cname = f"{name}/{container.get('name', 'unknown')}"
            resources = container.get("resources", {})
            if not resources.get("requests") or not resources.get("limits"):
                findings.append(Finding("deployment_hardening", "medium", cname,
                                          "missing resources.requests or resources.limits"))
            if "securityContext" not in container or not container.get("securityContext", {}).get("runAsNonRoot"):
                findings.append(Finding("deployment_hardening", "medium", cname,
                                          "no securityContext.runAsNonRoot=true set — container runs as whatever user its image's Dockerfile defaults to (root, for every Dockerfile in this repo today — see scan_dockerfiles)"))
            if not container.get("readinessProbe") and not container.get("livenessProbe"):
                findings.append(Finding("deployment_hardening", "low", cname,
                                          "no readiness/liveness probe configured"))
    return findings


def scan_rbac_wildcards(repo_root: str, values_file: str = "helm/housing-ecosystem/values.yaml") -> list[Finding]:
    findings: list[Finding] = []
    try:
        rendered = _render_chart(repo_root, values_file)
    except ScanExecutionError as e:
        return [Finding("rbac_wildcards", "medium", values_file, f"could not render chart to scan: {e}")]

    for doc in yaml.safe_load_all(rendered):
        if not doc or doc.get("kind") != "Role":
            continue
        name = doc.get("metadata", {}).get("name", "unknown")
        for rule in doc.get("rules", []):
            if "*" in rule.get("verbs", []) or "*" in rule.get("resources", []):
                findings.append(Finding("rbac_wildcards", "high", name,
                                          f"wildcard verb/resource in RBAC rule: {rule}"))
    return findings


def scan_secrets_template(repo_root: str) -> list[Finding]:
    """
    Checks helm/housing-ecosystem/templates/secrets.yaml's RAW (not
    rendered) text — every stringData value in this file is expected to
    reference `.Values.secrets.X` (populated at deploy time via --set,
    never committed — see values.yaml's own comment on this). A line
    with a real-looking hardcoded value instead of a `.Values` reference
    would mean a credential got committed to source control, which is
    exactly the kind of finding an insurer would want surfaced.
    """
    path = Path(repo_root) / "helm" / "housing-ecosystem" / "templates" / "secrets.yaml"
    if not path.exists():
        return [Finding("secrets_hygiene", "medium", str(path), "secrets.yaml not found — could not scan")]

    findings = []
    for lineno, line in enumerate(path.read_text().splitlines(), start=1):
        match = re.match(r"^\s*([A-Z_]+):\s*(.+)$", line)
        if not match:
            continue
        key, value = match.groups()
        if "{{" not in value and value.strip() not in ('""', "''"):
            findings.append(Finding("secrets_hygiene", "high", f"secrets.yaml:{lineno}",
                                      f"{key} does not reference .Values.secrets — possible hardcoded credential"))
    return findings


def scan_dockerfiles(repo_root: str) -> list[Finding]:
    """
    Every Dockerfile under deployment/*/Dockerfile in this repo runs as
    root (no `USER` instruction anywhere — confirmed by this same scan).
    Flagged at 'medium' rather than 'high': these are backend service
    containers with no untrusted user input executing arbitrary code
    inside them, not a multi-tenant or user-upload-processing service,
    so the blast radius of running as root is lower than it would be
    for, say, a service that shells out to user-supplied input — but
    it's still a real, fixable gap worth tracking.
    """
    findings = []
    deployment_dir = Path(repo_root) / "deployment"
    if not deployment_dir.exists():
        return [Finding("dockerfile_hardening", "medium", str(deployment_dir), "deployment/ directory not found")]

    for dockerfile in sorted(deployment_dir.glob("*/Dockerfile")):
        text = dockerfile.read_text()
        if not re.search(r"^\s*USER\s+\S+", text, re.MULTILINE):
            findings.append(Finding("dockerfile_hardening", "medium", str(dockerfile.relative_to(repo_root)),
                                      "no USER instruction — container runs as root"))
    return findings


def scan_unpinned_dependencies(repo_root: str) -> list[Finding]:
    findings = []
    deployment_dir = Path(repo_root) / "deployment"
    if not deployment_dir.exists():
        return [Finding("dependency_pinning", "low", str(deployment_dir), "deployment/ directory not found")]

    for req_file in sorted(deployment_dir.glob("*/requirements.txt")):
        unpinned = []
        for line in req_file.read_text().splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if "==" not in stripped:
                unpinned.append(stripped)
        if unpinned:
            findings.append(Finding("dependency_pinning", "low", str(req_file.relative_to(repo_root)),
                                      f"{len(unpinned)} unpinned dependency line(s): {', '.join(unpinned)}"))
    return findings


def run_all_scans(repo_root: str, values_file: str = "helm/housing-ecosystem/values.yaml") -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(scan_deployment_hardening(repo_root, values_file))
    findings.extend(scan_rbac_wildcards(repo_root, values_file))
    findings.extend(scan_secrets_template(repo_root))
    findings.extend(scan_dockerfiles(repo_root))
    findings.extend(scan_unpinned_dependencies(repo_root))
    logger.info("run_all_scans: %d finding(s)", len(findings))
    return findings
