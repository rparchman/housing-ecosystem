"""
Ties detection (metrics.py, logs.py) to decisions and actions (actions.py)
for the Monitoring & Logging Agent.

Decision policy per fired rule, in order:
  1. Always alert (webhook/Slack/email via the shared AlertService) and,
     if github_repo/github_token are configured, open-or-skip a GitHub
     issue (find_open_issue dedup means repeated firings of the same rule
     don't spam new issues).
  2. If the rule has an `action` set AND a `deployment` AND that
     deployment is actually allowed to take that action
     (config.RESTARTABLE_DEPLOYMENTS / config.SCALABLE_DEPLOYMENTS) AND
     it isn't on cooldown, execute the action (respecting dry_run).
  3. Otherwise, alert-only — this is the default for the built-in rules
     (see config.py: 5xx rate and pod-restart-count are alert-only by
     design, since blindly restarting on either is a common way to make
     an incident worse, not better).
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from monitor_agent import actions
from monitor_agent.config import Settings
from monitor_agent.cooldown import CooldownTracker
from monitor_agent.logs import LogCheckResult, evaluate_log_rules
from monitor_agent.metrics import MetricCheckResult, evaluate_metric_rules

logger = logging.getLogger(__name__)


@dataclass
class CheckSummary:
    started_at: str
    metric_results: list[MetricCheckResult] = field(default_factory=list)
    log_results: list[LogCheckResult] = field(default_factory=list)
    actions_taken: list[actions.ActionResult] = field(default_factory=list)
    issues: list[actions.ActionResult] = field(default_factory=list)

    def summary(self) -> dict:
        fired_metrics = [r.rule.name for r in self.metric_results if r.fired]
        fired_logs = [r.rule.name for r in self.log_results if r.fired]
        return {
            "started_at": self.started_at,
            "fired_metric_rules": fired_metrics,
            "fired_log_rules": fired_logs,
            "actions_taken": [{"action": a.action, "target": a.target, "success": a.success, "dry_run": a.dry_run, "detail": a.detail} for a in self.actions_taken],
            "issues": [{"target": i.target, "success": i.success, "detail": i.detail} for i in self.issues],
        }


def _target_allowed(deployment: str, action: str) -> bool:
    if action == "restart":
        from monitor_agent.config import RESTARTABLE_DEPLOYMENTS
        return deployment in RESTARTABLE_DEPLOYMENTS
    if action in ("scale_up", "scale"):
        from monitor_agent.config import SCALABLE_DEPLOYMENTS
        return deployment in SCALABLE_DEPLOYMENTS
    return False


def _handle_fired_rule(
    rule_name: str,
    deployment: Optional[str],
    action: Optional[str],
    description: str,
    detail_line: str,
    settings: Settings,
    cooldown: CooldownTracker,
    alert_fn,
    summary: CheckSummary,
) -> None:
    title = f"[monitor-agent] {rule_name} fired"
    body = f"{description}\n\n{detail_line}\n\ndry_run={settings.dry_run}"

    alert_fn(title, body)

    if settings.github_repo and settings.github_token:
        issue_result = actions.create_github_issue(
            settings.github_repo, settings.github_token, title, body,
            dry_run=settings.dry_run,
        )
        summary.issues.append(issue_result)

    if not (action and deployment):
        return  # alert-only rule
    if not _target_allowed(deployment, action):
        logger.info("rule %s wants action=%s on %s, but that deployment is not in the allowlist for this action — skipping", rule_name, action, deployment)
        return
    if cooldown.is_on_cooldown(deployment, action):
        remaining = cooldown.seconds_remaining(deployment, action)
        logger.info("rule %s: %s on %s is on cooldown (%.0fs remaining) — skipping", rule_name, action, deployment, remaining)
        return

    if action == "restart":
        result = actions.restart_deployment(deployment, namespace=settings.namespace, dry_run=settings.dry_run)
    elif action in ("scale_up", "scale"):
        # scale_up requests max_replicas outright rather than reading the
        # deployment's current replica count and incrementing it — this
        # module deliberately has no read-path back to the cluster for
        # "current replicas" (that's compute_agent's job: real
        # workload-aware sizing). scale_deployment() clamps into
        # [min_replicas, max_replicas] regardless, so this is a coarse,
        # safe "scale up to the configured ceiling" action, not
        # fine-grained autoscaling.
        result = actions.scale_deployment(
            deployment, replicas=settings.max_replicas, namespace=settings.namespace,
            dry_run=settings.dry_run, min_replicas=settings.min_replicas, max_replicas=settings.max_replicas,
        )
    else:
        return

    summary.actions_taken.append(result)
    if result.success and not result.dry_run:
        cooldown.record(deployment, action)


def run_check(settings: Settings, cooldown: CooldownTracker, alert_fn) -> CheckSummary:
    from monitor_agent.config import load_log_rules, load_metric_rules

    summary = CheckSummary(started_at=datetime.now(timezone.utc).isoformat())

    summary.metric_results = evaluate_metric_rules(settings.prometheus_url, load_metric_rules())
    summary.log_results = evaluate_log_rules(settings.loki_url, load_log_rules())

    for r in summary.metric_results:
        if r.fired:
            _handle_fired_rule(
                r.rule.name, r.rule.deployment, r.rule.action, r.rule.description,
                f"value={r.value} threshold={r.rule.threshold}",
                settings, cooldown, alert_fn, summary,
            )

    for r in summary.log_results:
        if r.fired:
            _handle_fired_rule(
                r.rule.name, r.rule.deployment, r.rule.action, r.rule.description,
                f"match_count={r.match_count} threshold={r.rule.threshold} lookback_minutes={r.rule.lookback_minutes}",
                settings, cooldown, alert_fn, summary,
            )

    return summary
