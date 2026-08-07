"""
Read-only git helpers for the CI/CD Pipeline Agent — "watch git repo for
changes" is implemented as reacting to GitHub's own push/PR webhook
triggers (see .github/workflows/cicd-housing-ecosystem.yml, which already
does this correctly) rather than a separate polling process that would
duplicate what GitHub already does natively. What this module actually
adds: given the two commits GitHub hands a workflow run (base/head),
classify *what kind* of change happened, so the caller can decide which
validation/deploy steps are actually relevant — e.g. a docs-only PR
doesn't need a Helm dry-run.
"""
import logging
import subprocess
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


class GitCommandError(Exception):
    pass


def _run_git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args], capture_output=True, text=True, timeout=30, check=False,
        )
    except (subprocess.SubprocessError, OSError) as e:
        raise GitCommandError(f"git {' '.join(args)} failed to execute: {e}") from e

    if result.returncode != 0:
        raise GitCommandError(f"git {' '.join(args)} exited {result.returncode}: {result.stderr.strip()}")
    return result.stdout


@dataclass
class ChangeSet:
    files: list[str] = field(default_factory=list)

    def matches(self, *prefixes: str) -> bool:
        return any(f.startswith(prefixes) for f in self.files)

    @property
    def touches_helm(self) -> bool:
        return self.matches("helm/")

    @property
    def touches_api(self) -> bool:
        return self.matches("api/", "deployment/api/", "pipeline/")

    @property
    def touches_web(self) -> bool:
        return self.matches("apps/web/", "deployment/web/")

    @property
    def touches_county_agent(self) -> bool:
        return self.matches("county_agent/", "deployment/county-agent/")

    @property
    def touches_cicd_agent(self) -> bool:
        return self.matches("cicd_agent/", "deployment/cicd-agent/")

    @property
    def touches_monitor_agent(self) -> bool:
        return self.matches("monitor_agent/", "deployment/monitor-agent/")

    @property
    def touches_compute_agent(self) -> bool:
        return self.matches("compute_agent/", "deployment/compute-agent/")

    @property
    def touches_storage_agent(self) -> bool:
        return self.matches("storage_agent/", "deployment/storage-agent/")

    @property
    def touches_procurement_agent(self) -> bool:
        return self.matches("procurement_agent/", "deployment/procurement-agent/")

    @property
    def touches_marketing_agent(self) -> bool:
        return self.matches("marketing_agent/", "deployment/marketing-agent/")

    @property
    def touches_risk_agent(self) -> bool:
        return self.matches("risk_agent/", "deployment/risk-agent/")

    @property
    def touches_migrations(self) -> bool:
        return self.matches("db/migrations/")

    @property
    def is_docs_only(self) -> bool:
        return len(self.files) > 0 and all(f.startswith(("docs/", "README")) for f in self.files)


def get_changed_files(base_ref: str, head_ref: str = "HEAD") -> ChangeSet:
    """
    Files changed between base_ref and head_ref (e.g. "origin/main" and
    the PR's head sha, or the previous deployed sha and the current one).
    Raises GitCommandError if either ref doesn't exist locally (the
    caller — a GitHub Actions job — needs `fetch-depth: 0` or an explicit
    fetch of base_ref for this to resolve; cicd-housing-ecosystem.yml
    already sets `fetch-depth: 0`, so this works as-is there).
    """
    output = _run_git("diff", "--name-only", f"{base_ref}...{head_ref}")
    files = [line.strip() for line in output.splitlines() if line.strip()]
    return ChangeSet(files=files)


def get_current_sha() -> str:
    return _run_git("rev-parse", "HEAD").strip()


def get_short_sha() -> str:
    return _run_git("rev-parse", "--short", "HEAD").strip()
