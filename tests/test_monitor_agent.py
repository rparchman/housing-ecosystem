"""
Tests for the Monitoring & Logging Agent (monitor_agent/).

Covers the genuinely new, safety-relevant logic: the cooldown tracker
(monitor_agent/cooldown.py — the first flapping guard for an *unattended*,
interval-triggered agent in this codebase, distinct from cicd_agent's
staging-gate which only fires on an explicit human/CI-triggered call),
scale-bound clamping (monitor_agent/actions.py), the dry_run/allowlist/
cooldown decision gate (monitor_agent/orchestrator.py), and GitHub issue
dedup (monitor_agent/actions.py:find_open_issue).

Verification note: this file was written and reviewed by careful manual
trace of the real modules rather than by executing it in this sandbox —
the sandbox's shell/VM was unavailable for the entirety of this agent's
build (confirmed via repeated retries), which broke the established
verification discipline used for county_agent and cicd_agent earlier this
session (hand-run stub harness -> transcribe into pytest). Run this file
for real (`pytest tests/test_monitor_agent.py -v`) before trusting it —
flagging this explicitly rather than presenting it as hand-verified when
it wasn't.
"""
import time
from unittest.mock import patch

import pytest

from monitor_agent import actions
from monitor_agent.cooldown import CooldownTracker
from monitor_agent.config import (
    RESTARTABLE_DEPLOYMENTS,
    SCALABLE_DEPLOYMENTS,
    Settings,
    _env_bool,
    _env_int,
)
from monitor_agent.orchestrator import _target_allowed, run_check


# --- cooldown.CooldownTracker ----------------------------------------------

def test_cooldown_not_active_before_any_action():
    tracker = CooldownTracker(cooldown_seconds=900)
    assert tracker.is_on_cooldown("housing-ecosystem-api", "restart") is False
    assert tracker.seconds_remaining("housing-ecosystem-api", "restart") == 0.0


def test_cooldown_active_immediately_after_recording():
    tracker = CooldownTracker(cooldown_seconds=900)
    now = 1_000_000.0
    tracker.record("housing-ecosystem-api", "restart", now=now)
    assert tracker.is_on_cooldown("housing-ecosystem-api", "restart", now=now + 1) is True
    assert tracker.seconds_remaining("housing-ecosystem-api", "restart", now=now + 1) == pytest.approx(899.0)


def test_cooldown_expires_after_window():
    tracker = CooldownTracker(cooldown_seconds=900)
    now = 1_000_000.0
    tracker.record("housing-ecosystem-api", "restart", now=now)
    assert tracker.is_on_cooldown("housing-ecosystem-api", "restart", now=now + 901) is False
    assert tracker.seconds_remaining("housing-ecosystem-api", "restart", now=now + 901) == 0.0


def test_cooldown_is_scoped_per_target_and_action():
    tracker = CooldownTracker(cooldown_seconds=900)
    now = 1_000_000.0
    tracker.record("housing-ecosystem-api", "restart", now=now)
    # Different action, same target -> not on cooldown
    assert tracker.is_on_cooldown("housing-ecosystem-api", "scale", now=now + 1) is False
    # Same action, different target -> not on cooldown
    assert tracker.is_on_cooldown("housing-ecosystem-web", "restart", now=now + 1) is False


# --- config env parsing -----------------------------------------------------

def test_env_bool_defaults_when_unset(monkeypatch):
    monkeypatch.delenv("MONITOR_AGENT_DRY_RUN", raising=False)
    assert _env_bool("MONITOR_AGENT_DRY_RUN", True) is True
    assert _env_bool("MONITOR_AGENT_DRY_RUN", False) is False


@pytest.mark.parametrize("raw,expected", [
    ("true", True), ("True", True), ("1", True), ("yes", True), ("on", True),
    ("false", False), ("0", False), ("no", False), ("garbage", False),
])
def test_env_bool_parses_common_truthy_falsy_strings(monkeypatch, raw, expected):
    monkeypatch.setenv("MONITOR_AGENT_DRY_RUN", raw)
    assert _env_bool("MONITOR_AGENT_DRY_RUN", True) is expected


def test_env_int_falls_back_to_default_on_bad_value(monkeypatch):
    monkeypatch.setenv("MONITOR_CHECK_INTERVAL_SECONDS", "not-a-number")
    assert _env_int("MONITOR_CHECK_INTERVAL_SECONDS", 60) == 60


def test_env_int_parses_valid_value(monkeypatch):
    monkeypatch.setenv("MONITOR_CHECK_INTERVAL_SECONDS", "30")
    assert _env_int("MONITOR_CHECK_INTERVAL_SECONDS", 60) == 30


# --- actions.scale_deployment: bound clamping -------------------------------

def test_scale_deployment_dry_run_does_not_call_kubectl():
    with patch("monitor_agent.actions.subprocess.run") as mock_run:
        result = actions.scale_deployment("housing-ecosystem-scheduler", replicas=3, dry_run=True)
    mock_run.assert_not_called()
    assert result.success is True
    assert result.dry_run is True


def test_scale_deployment_clamps_above_max():
    with patch("monitor_agent.actions.subprocess.run") as mock_run:
        result = actions.scale_deployment(
            "housing-ecosystem-scheduler", replicas=99, dry_run=True, min_replicas=1, max_replicas=4,
        )
    assert "replicas=4" in result.detail
    assert "clamped" in result.detail


def test_scale_deployment_clamps_below_min():
    with patch("monitor_agent.actions.subprocess.run") as mock_run:
        result = actions.scale_deployment(
            "housing-ecosystem-scheduler", replicas=0, dry_run=True, min_replicas=1, max_replicas=4,
        )
    # Never allowed to scale to 0 — that's an outage, not a cost saving.
    assert "replicas=1" in result.detail


def test_scale_deployment_live_invokes_kubectl_with_clamped_value(monkeypatch):
    class FakeCompleted:
        returncode = 0
        stdout = "deployment.apps/housing-ecosystem-scheduler scaled"
        stderr = ""

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return FakeCompleted()

    monkeypatch.setattr(actions.subprocess, "run", fake_run)
    result = actions.scale_deployment(
        "housing-ecosystem-scheduler", replicas=99, dry_run=False, min_replicas=1, max_replicas=4,
    )
    assert result.success is True
    assert "--replicas=4" in captured["cmd"]


# --- actions: GitHub issue dedup --------------------------------------------

def test_create_github_issue_dry_run_skips_creation_but_still_checks_for_duplicates(monkeypatch):
    monkeypatch.setattr(actions, "find_open_issue", lambda repo, token, title, timeout=10.0: None)
    result = actions.create_github_issue("owner/repo", "tok", "title", "body", dry_run=True)
    assert result.success is True
    assert result.dry_run is True
    assert "no issue created" in result.detail


def test_create_github_issue_skips_when_duplicate_open_issue_exists(monkeypatch):
    monkeypatch.setattr(
        actions, "find_open_issue",
        lambda repo, token, title, timeout=10.0: {"number": 42, "html_url": "https://github.com/owner/repo/issues/42"},
    )
    with patch("monitor_agent.actions.requests.post") as mock_post:
        result = actions.create_github_issue("owner/repo", "tok", "title", "body", dry_run=False)
    mock_post.assert_not_called()
    assert result.success is True
    assert "already exists" in result.detail


# --- orchestrator: action-target allowlist -----------------------------------

def test_target_allowed_restart_covers_api_and_web():
    assert _target_allowed("housing-ecosystem-api", "restart") is True
    assert _target_allowed("housing-ecosystem-web", "restart") is True


def test_target_allowed_scale_excludes_hpa_managed_api_and_web():
    # api/web have HPAs (helm/housing-ecosystem/templates/hpa.yaml) — a
    # manual scale on either would just fight the HPA controller.
    assert _target_allowed("housing-ecosystem-api", "scale") is False
    assert _target_allowed("housing-ecosystem-web", "scale") is False
    assert _target_allowed("housing-ecosystem-scheduler", "scale") is True


def test_target_allowed_unknown_deployment_rejected_for_both_actions():
    assert _target_allowed("some-other-deployment", "restart") is False
    assert _target_allowed("some-other-deployment", "scale") is False


def test_restartable_and_scalable_lists_are_consistent_with_hpa_exclusion():
    # Sanity check the two config lists directly, not just _target_allowed's
    # wrapping of them — catches a future edit to config.py that
    # accidentally re-adds api/web to SCALABLE_DEPLOYMENTS.
    assert "housing-ecosystem-api" not in SCALABLE_DEPLOYMENTS
    assert "housing-ecosystem-web" not in SCALABLE_DEPLOYMENTS
    assert "housing-ecosystem-api" in RESTARTABLE_DEPLOYMENTS
    assert "housing-ecosystem-web" in RESTARTABLE_DEPLOYMENTS


# --- orchestrator.run_check: end-to-end decision gating ---------------------

def _settings(**overrides) -> Settings:
    defaults = dict(
        prometheus_url=None, loki_url=None, dry_run=True,
        check_interval_seconds=60, cooldown_seconds=900,
        max_replicas=4, min_replicas=1,
        github_repo=None, github_token=None, namespace="default",
    )
    defaults.update(overrides)
    return Settings(**defaults)


def test_run_check_with_no_prometheus_or_loki_configured_fires_nothing(monkeypatch):
    alerts = []
    summary = run_check(_settings(), CooldownTracker(cooldown_seconds=900), lambda t, b: alerts.append((t, b)))
    assert summary.actions_taken == []
    assert all(not r.fired for r in summary.metric_results)
    assert all(not r.fired for r in summary.log_results)
    assert alerts == []  # nothing fired -> nothing alerted


def test_run_check_alert_only_rule_does_not_execute_action(monkeypatch):
    # api_5xx_rate is alert-only (action=None) by design in config.py's
    # default rules — force it to fire and confirm no restart/scale call
    # happens even though the rule names a deployment.
    from monitor_agent import orchestrator as orchestrator_module
    from monitor_agent.metrics import MetricCheckResult
    from monitor_agent.config import load_metric_rules

    fired_rule = load_metric_rules()[0]  # api_5xx_rate
    assert fired_rule.action is None  # confirms the premise of this test

    # orchestrator.py did `from monitor_agent.metrics import
    # evaluate_metric_rules`, which binds a separate name in
    # orchestrator's own module namespace — patching monitor_agent.metrics
    # itself would NOT affect what run_check() actually calls, so the
    # patch target has to be the orchestrator module, not the metrics
    # module it imported from.
    monkeypatch.setattr(
        orchestrator_module, "evaluate_metric_rules",
        lambda url, rules: [MetricCheckResult(rule=fired_rule, fired=True, value=99.0)],
    )
    with patch("monitor_agent.orchestrator.actions.restart_deployment") as mock_restart, \
         patch("monitor_agent.orchestrator.actions.scale_deployment") as mock_scale:
        alerts = []
        run_check(_settings(), CooldownTracker(cooldown_seconds=900), lambda t, b: alerts.append((t, b)))

    mock_restart.assert_not_called()
    mock_scale.assert_not_called()
    assert len(alerts) == 1  # still alerted


def test_run_check_actionable_rule_respects_cooldown(monkeypatch):
    from monitor_agent import orchestrator as orchestrator_module
    from monitor_agent.metrics import MetricCheckResult
    from monitor_agent.config import MetricRule

    actionable_rule = MetricRule(
        name="synthetic_actionable", query="up", threshold=1,
        deployment="housing-ecosystem-scheduler", action="restart",
    )
    # See the comment in test_run_check_alert_only_rule_does_not_execute_action
    # on why this patches orchestrator_module, not the metrics module.
    monkeypatch.setattr(
        orchestrator_module, "evaluate_metric_rules",
        lambda url, rules: [MetricCheckResult(rule=actionable_rule, fired=True, value=1.0)],
    )

    cooldown = CooldownTracker(cooldown_seconds=900)
    cooldown.record("housing-ecosystem-scheduler", "restart")  # already on cooldown

    with patch("monitor_agent.orchestrator.actions.restart_deployment") as mock_restart:
        summary = run_check(_settings(), cooldown, lambda t, b: None)

    mock_restart.assert_not_called()
    assert summary.actions_taken == []


def test_run_check_actionable_rule_executes_and_records_cooldown_when_live(monkeypatch):
    from monitor_agent import orchestrator as orchestrator_module
    from monitor_agent.metrics import MetricCheckResult
    from monitor_agent.config import MetricRule

    actionable_rule = MetricRule(
        name="synthetic_actionable", query="up", threshold=1,
        deployment="housing-ecosystem-scheduler", action="restart",
    )
    # See the comment in test_run_check_alert_only_rule_does_not_execute_action
    # on why this patches orchestrator_module, not the metrics module.
    monkeypatch.setattr(
        orchestrator_module, "evaluate_metric_rules",
        lambda url, rules: [MetricCheckResult(rule=actionable_rule, fired=True, value=1.0)],
    )

    cooldown = CooldownTracker(cooldown_seconds=900)
    fake_result = actions.ActionResult("restart", "housing-ecosystem-scheduler", success=True, dry_run=False)

    with patch("monitor_agent.orchestrator.actions.restart_deployment", return_value=fake_result) as mock_restart:
        summary = run_check(_settings(dry_run=False), cooldown, lambda t, b: None)

    mock_restart.assert_called_once()
    assert len(summary.actions_taken) == 1
    # A real (non-dry-run) successful action must record the cooldown,
    # otherwise the very next check-loop tick would fire it again.
    assert cooldown.is_on_cooldown("housing-ecosystem-scheduler", "restart") is True


def test_run_check_dry_run_action_does_not_record_cooldown(monkeypatch):
    # Dry-run actions are informational ("would have restarted X") and
    # never touch the cluster — they also shouldn't block a REAL action
    # later if dry_run gets turned off mid-incident, so cooldown must not
    # be recorded for a dry-run result.
    from monitor_agent import orchestrator as orchestrator_module
    from monitor_agent.metrics import MetricCheckResult
    from monitor_agent.config import MetricRule

    actionable_rule = MetricRule(
        name="synthetic_actionable", query="up", threshold=1,
        deployment="housing-ecosystem-scheduler", action="restart",
    )
    # See the comment in test_run_check_alert_only_rule_does_not_execute_action
    # on why this patches orchestrator_module, not the metrics module.
    monkeypatch.setattr(
        orchestrator_module, "evaluate_metric_rules",
        lambda url, rules: [MetricCheckResult(rule=actionable_rule, fired=True, value=1.0)],
    )

    cooldown = CooldownTracker(cooldown_seconds=900)
    summary = run_check(_settings(dry_run=True), cooldown, lambda t, b: None)

    assert len(summary.actions_taken) == 1
    assert summary.actions_taken[0].dry_run is True
    assert cooldown.is_on_cooldown("housing-ecosystem-scheduler", "restart") is False
