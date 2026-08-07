"""
YAML + Helm validation for the CI/CD Pipeline Agent.

One thing learned firsthand earlier in this same session and applied
deliberately here: files under helm/**/templates/ are Go-template YAML
(`{{ .Values.foo }}`), not plain YAML — running yaml.safe_load directly
against them either raises or silently "succeeds" on nonsense, because
`{{ ... }}` isn't valid YAML on its own. Plain yaml.safe_load is only
correct for the *rendered* output or for genuinely plain YAML files
(values*.yaml, Chart.yaml, docker-compose.yml, GitHub Actions workflows).
Template files are validated instead via `helm template` — actually
rendering them with real values is the only way to catch a broken
template, and it's also a dry run (no cluster access, no side effects),
so it's safe to run on every PR, not just before a real deploy.
"""
import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    check: str
    target: str
    passed: bool
    detail: str = ""


@dataclass
class ValidationReport:
    results: list[ValidationResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    def summary(self) -> dict:
        return {
            "passed": self.passed,
            "checks_run": len(self.results),
            "checks_failed": sum(1 for r in self.results if not r.passed),
        }


def _is_helm_template(path: str) -> bool:
    return "/templates/" in path.replace("\\", "/") and path.endswith((".yaml", ".yml"))


def validate_plain_yaml(paths: list[str]) -> list[ValidationResult]:
    """
    Plain yaml.safe_load syntax check — only for non-templated YAML.
    Helm template files are skipped here (see module docstring) and
    should go through validate_helm_templates instead.
    """
    results = []
    for path in paths:
        if _is_helm_template(path):
            continue
        p = Path(path)
        if not p.exists() or p.suffix not in (".yaml", ".yml"):
            continue
        try:
            yaml.safe_load(p.read_text())
            results.append(ValidationResult("yaml_syntax", path, True))
        except yaml.YAMLError as e:
            results.append(ValidationResult("yaml_syntax", path, False, str(e)))
    return results


def helm_lint(chart_dir: str = "helm/housing-ecosystem") -> ValidationResult:
    try:
        result = subprocess.run(
            ["helm", "lint", chart_dir], capture_output=True, text=True, timeout=60,
        )
    except (subprocess.SubprocessError, OSError) as e:
        return ValidationResult("helm_lint", chart_dir, False, f"failed to execute: {e}")

    passed = result.returncode == 0
    return ValidationResult("helm_lint", chart_dir, passed, result.stdout + result.stderr if not passed else "")


def helm_template_dry_run(
    values_file: str,
    chart_dir: str = "helm/housing-ecosystem",
    release_name: str = "dry-run",
) -> ValidationResult:
    """
    Renders the chart with a specific values file — this is what actually
    validates Go-template YAML correctly (see module docstring). No
    cluster contact at all (`helm template` is pure local rendering), so
    this is safe to run unconditionally, unlike an actual deploy.
    """
    try:
        result = subprocess.run(
            ["helm", "template", release_name, chart_dir, "-f", values_file],
            capture_output=True, text=True, timeout=60,
        )
    except (subprocess.SubprocessError, OSError) as e:
        return ValidationResult("helm_template", values_file, False, f"failed to execute: {e}")

    passed = result.returncode == 0
    return ValidationResult("helm_template", values_file, passed, result.stderr if not passed else "")


def validate_helm_templates(
    values_files: list[str] = None,
    chart_dir: str = "helm/housing-ecosystem",
) -> list[ValidationResult]:
    values_files = values_files or [
        f"{chart_dir}/values.yaml",
        f"{chart_dir}/values-staging.yaml",
        f"{chart_dir}/values-prod.yaml",
    ]
    results = [helm_lint(chart_dir)]
    for vf in values_files:
        results.append(helm_template_dry_run(vf, chart_dir=chart_dir))
    return results


def run_full_validation(changed_files: list[str]) -> ValidationReport:
    """
    Entry point used by cicd_agent/main.py's POST /validate. Always runs
    the Helm checks (cheap, no cluster contact, and a values file could
    be broken even if the diff that triggered this run didn't touch it
    directly — e.g. a Chart.yaml change) plus plain-YAML syntax checks
    scoped to whatever files actually changed.
    """
    report = ValidationReport()
    report.results.extend(validate_plain_yaml(changed_files))
    report.results.extend(validate_helm_templates())
    return report
