"""
In-memory per-target cooldown tracker — the flapping guard for
monitor_agent/actions.py.

Without this, a deployment stuck in a genuine crash loop (or a
consistently-firing rule due to a bad threshold) would get restarted or
scaled on every single check-loop iteration, which for the default
60-second interval (monitor_agent/config.py's check_interval_seconds)
would mean an action every minute — actively harmful, not helpful. This
is deliberately process-local (not Redis/DB-backed): matches this
agent's single-replica deployment model (see
helm/housing-ecosystem/templates/monitor-agent-deployment.yaml), the same
reasoning county_agent/main.py already documents for its own in-memory
_run_in_progress/_last_run state.
"""
import time
from dataclasses import dataclass, field


@dataclass
class CooldownTracker:
    cooldown_seconds: int
    _last_action_at: dict[str, float] = field(default_factory=dict)

    def _key(self, target: str, action: str) -> str:
        return f"{action}:{target}"

    def is_on_cooldown(self, target: str, action: str, now: float = None) -> bool:
        now = time.time() if now is None else now
        last = self._last_action_at.get(self._key(target, action))
        if last is None:
            return False
        return (now - last) < self.cooldown_seconds

    def record(self, target: str, action: str, now: float = None) -> None:
        now = time.time() if now is None else now
        self._last_action_at[self._key(target, action)] = now

    def seconds_remaining(self, target: str, action: str, now: float = None) -> float:
        now = time.time() if now is None else now
        last = self._last_action_at.get(self._key(target, action))
        if last is None:
            return 0.0
        remaining = self.cooldown_seconds - (now - last)
        return max(0.0, remaining)
