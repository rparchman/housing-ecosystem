"""
Tests for the Compute Optimization Agent (compute_agent/).

Covers the genuinely new logic: k8s resource-string parsing (compute_agent/
analyze.py — the first place in this repo that parses "250m"/"256Mi"
style strings back into numbers, needed to compare against Prometheus's
raw core/byte units), the scaling-recommendation thresholds, pg_stat_statements
graceful-absence handling, and scale.py's safety rails (HPA bound
validation, VPA's hard-coded updateMode="Off", node-move's
not-configured skip).

Verification note: same disclosure as tests/test_monitor_agent.py — the
sandbox's shell was unavailable for this agent's entire build (repeated
retries all failed), so this file was written and reviewed by careful
manual trace of the real modules rather than executed. Run it for real
(`pytest tests/test_compute_agent.py -v`) before trusting it.
"""
from contextlib import contextmanager
from unittest.mock import patch

import pytest

from compute_agent import analyze, scale
from compute_agent.analyze import ConfigReadError, _parse_cpu, _parse_memory


# --- k8s resource string parsing --------------------------------------------

@pytest.mark.parametrize("raw,expected_cores", [
    ("250m", 0.25),
    ("1000m", 1.0),
    ("1", 1.0),
    ("2", 2.0),
    ("500m", 0.5),
])
def test_parse_cpu(raw, expected_cores):
    assert _parse_cpu(raw) == pytest.approx(expected_cores)


@pytest.mark.parametrize("raw,expected_bytes", [
    ("256Mi", 256 * 1024 ** 2),
    ("1Gi", 1024 ** 3),
    ("512Ki", 512 * 1024),
    ("134217728", 134217728.0),
])
def test_parse_memory(raw, expected_bytes):
    assert _parse_memory(raw) == pytest.approx(expected_bytes)


def test_parse_memory_rejects_unknown_unit():
    with pytest.raises(ConfigReadError):
        _parse_memory("256Xi")


def test_parse_memory_rejects_garbage():
    with pytest.raises(ConfigReadError):
        _parse_memory("not-a-size")


# --- read_configured_resources: real values.yaml round-trip ----------------

_SAMPLE_VALUES_YAML = """
api:
  image: some/image:tag
  resources:
    requests:
      cpu: "250m"
      memory: "256Mi"
    limits:
      cpu: "500m"
      memory: "512Mi"

web:
  image: some/image:tag
"""


def test_read_configured_resources_parses_real_shaped_yaml(tmp_path):
    values_file = tmp_path / "values.yaml"
    values_file.write_text(_SAMPLE_VALUES_YAML)

    resources = analyze.read_configured_resources(str(values_file), "housing-ecosystem-api")

    assert resources is not None
    assert resources.cpu_request == pytest.approx(0.25)
    assert resources.cpu_limit == pytest.approx(0.5)
    assert resources.memory_request == pytest.approx(256 * 1024 ** 2)
    assert resources.memory_limit == pytest.approx(512 * 1024 ** 2)


def test_read_configured_resources_returns_none_when_service_has_no_resources_block(tmp_path):
    values_file = tmp_path / "values.yaml"
    values_file.write_text(_SAMPLE_VALUES_YAML)

    # web has no `resources:` key in the sample above.
    assert analyze.read_configured_resources(str(values_file), "housing-ecosystem-web") is None


def test_read_configured_resources_returns_none_for_unknown_deployment(tmp_path):
    values_file = tmp_path / "values.yaml"
    values_file.write_text(_SAMPLE_VALUES_YAML)

    assert analyze.read_configured_resources(str(values_file), "some-other-deployment") is None


def test_read_configured_resources_raises_for_missing_file():
    with pytest.raises(ConfigReadError):
        analyze.read_configured_resources("/nonexistent/values.yaml", "housing-ecosystem-api")


# --- analyze_deployment: recommendation thresholds --------------------------

def test_analyze_deployment_no_prometheus_configured_returns_no_data(tmp_path):
    values_file = tmp_path / "values.yaml"
    values_file.write_text(_SAMPLE_VALUES_YAML)

    results = analyze.analyze_deployment(
        "housing-ecosystem-api", prometheus_url=None, values_file=str(values_file),
        namespace="default", lookback_hours=168, underutilized_threshold=0.3, overutilized_threshold=0.85,
    )
    assert len(results) == 2  # cpu + memory
    assert all(r.recommendation == "no_data" for r in results)


def test_analyze_deployment_flags_underutilized_as_lower_request(tmp_path, monkeypatch):
    values_file = tmp_path / "values.yaml"
    values_file.write_text(_SAMPLE_VALUES_YAML)

    # cpu_request is 0.25 cores; observed avg 0.02 cores is 8% of that —
    # well under the 30% default threshold.
    monkeypatch.setattr(analyze, "query_instant", lambda url, query: 0.02)

    results = analyze.analyze_deployment(
        "housing-ecosystem-api", prometheus_url="http://prom", values_file=str(values_file),
        namespace="default", lookback_hours=168, underutilized_threshold=0.3, overutilized_threshold=0.85,
    )
    cpu_result = next(r for r in results if r.resource == "cpu")
    assert cpu_result.recommendation == "lower_request"


def test_analyze_deployment_flags_overutilized_as_raise_limit(tmp_path, monkeypatch):
    values_file = tmp_path / "values.yaml"
    values_file.write_text(_SAMPLE_VALUES_YAML)

    # cpu_limit is 0.5 cores; observed avg 0.48 cores is 96% of that —
    # above the 85% default threshold. Also 192% of the 0.25 request, so
    # it must NOT be flagged lower_request (raise_limit takes priority
    # when both could theoretically apply, but here utilization of
    # request is > 1.0 so underutilized doesn't even trigger).
    monkeypatch.setattr(analyze, "query_instant", lambda url, query: 0.48)

    results = analyze.analyze_deployment(
        "housing-ecosystem-api", prometheus_url="http://prom", values_file=str(values_file),
        namespace="default", lookback_hours=168, underutilized_threshold=0.3, overutilized_threshold=0.85,
    )
    cpu_result = next(r for r in results if r.resource == "cpu")
    assert cpu_result.recommendation == "raise_limit"


def test_analyze_deployment_flags_normal_usage_as_ok(tmp_path, monkeypatch):
    values_file = tmp_path / "values.yaml"
    values_file.write_text(_SAMPLE_VALUES_YAML)

    # 0.15 cores is 60% of the 0.25 request and 30% of the 0.5 limit —
    # comfortably between both thresholds.
    monkeypatch.setattr(analyze, "query_instant", lambda url, query: 0.15)

    results = analyze.analyze_deployment(
        "housing-ecosystem-api", prometheus_url="http://prom", values_file=str(values_file),
        namespace="default", lookback_hours=168, underutilized_threshold=0.3, overutilized_threshold=0.85,
    )
    cpu_result = next(r for r in results if r.resource == "cpu")
    assert cpu_result.recommendation == "ok"


def test_analyze_deployment_prometheus_unreachable_is_no_data_not_a_crash(tmp_path, monkeypatch):
    values_file = tmp_path / "values.yaml"
    values_file.write_text(_SAMPLE_VALUES_YAML)

    def raise_unavailable(url, query):
        raise analyze.PrometheusUnavailable("connection refused")

    monkeypatch.setattr(analyze, "query_instant", raise_unavailable)

    results = analyze.analyze_deployment(
        "housing-ecosystem-api", prometheus_url="http://prom", values_file=str(values_file),
        namespace="default", lookback_hours=168, underutilized_threshold=0.3, overutilized_threshold=0.85,
    )
    assert all(r.recommendation == "no_data" for r in results)


# --- detect_inefficient_queries: extension-absence handling -----------------

class _FakeCursor:
    def __init__(self, extension_present: bool, rows: list[dict]):
        self._extension_present = extension_present
        self._rows = rows
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return {"?column?": 1} if self._extension_present else None

    def fetchall(self):
        return self._rows


@contextmanager
def _fake_get_cursor_factory(extension_present, rows):
    cur = _FakeCursor(extension_present, rows)

    @contextmanager
    def _get_cursor():
        yield cur

    yield _get_cursor


def test_detect_inefficient_queries_returns_false_when_extension_missing():
    with _fake_get_cursor_factory(extension_present=False, rows=[]) as get_cursor:
        available, stats = analyze.detect_inefficient_queries(get_cursor)
    assert available is False
    assert stats == []


def test_detect_inefficient_queries_returns_stats_when_extension_present():
    rows = [
        {"query": "SELECT * FROM parcels", "calls": 100, "total_exec_time": 5000.0, "mean_exec_time": 50.0, "rows": 10000},
    ]
    with _fake_get_cursor_factory(extension_present=True, rows=rows) as get_cursor:
        available, stats = analyze.detect_inefficient_queries(get_cursor)
    assert available is True
    assert len(stats) == 1
    assert stats[0].query == "SELECT * FROM parcels"
    assert stats[0].calls == 100


# --- scale.py: HPA bound validation ------------------------------------------

def test_patch_hpa_bounds_dry_run_does_not_call_kubectl():
    with patch("compute_agent.scale.subprocess.run") as mock_run:
        result = scale.patch_hpa_bounds("housing-ecosystem-api", min_replicas=1, max_replicas=4, dry_run=True)
    mock_run.assert_not_called()
    assert result.success is True
    assert result.dry_run is True


def test_patch_hpa_bounds_refuses_min_below_one():
    result = scale.patch_hpa_bounds("housing-ecosystem-api", min_replicas=0, max_replicas=4, dry_run=True)
    assert result.success is False
    assert "below 1" in result.detail


def test_patch_hpa_bounds_refuses_max_below_min():
    result = scale.patch_hpa_bounds("housing-ecosystem-api", min_replicas=5, max_replicas=2, dry_run=True)
    assert result.success is False
    assert "must be >=" in result.detail


def test_patch_hpa_bounds_live_invokes_kubectl(monkeypatch):
    class FakeCompleted:
        returncode = 0
        stdout = "patched"
        stderr = ""

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return FakeCompleted()

    monkeypatch.setattr(scale.subprocess, "run", fake_run)
    result = scale.patch_hpa_bounds("housing-ecosystem-api", min_replicas=2, max_replicas=6, dry_run=False)

    assert result.success is True
    assert "hpa" in captured["cmd"]
    assert "housing-ecosystem-api-hpa" in captured["cmd"]


# --- scale.py: VPA is always Off-mode, never auto-applies mutating modes ----

def test_apply_vpa_skips_cleanly_when_crd_not_installed(monkeypatch):
    monkeypatch.setattr(scale, "vpa_crd_installed", lambda: False)
    with patch("compute_agent.scale.subprocess.run") as mock_run:
        result = scale.apply_recommendation_only_vpa("housing-ecosystem-api", dry_run=False)
    mock_run.assert_not_called()
    assert result.success is True  # "not installed" is not a failure
    assert "not installed" in result.detail


def test_apply_vpa_manifest_always_uses_off_mode(monkeypatch):
    monkeypatch.setattr(scale, "vpa_crd_installed", lambda: True)
    captured = {}

    def fake_run(cmd, input=None, **kwargs):
        captured["manifest"] = input
        class FakeCompleted:
            returncode = 0
            stdout = "applied"
            stderr = ""
        return FakeCompleted()

    monkeypatch.setattr(scale.subprocess, "run", fake_run)
    result = scale.apply_recommendation_only_vpa("housing-ecosystem-api", dry_run=False)

    assert result.success is True
    assert 'updateMode: "Off"' in captured["manifest"]
    # Assert on the updateMode VALUES, not bare substrings: the manifest
    # legitimately contains the word "Auto" inside "VerticalPodAutoscaler"
    # (kind/apiVersion), so `"Auto" not in manifest` can never pass and was
    # testing nothing. What actually matters is that VPA is never allowed to
    # evict and resize pods on its own — only "Off" (recommendation-only).
    assert 'updateMode: "Auto"' not in captured["manifest"]
    assert 'updateMode: "Recreate"' not in captured["manifest"]
    assert 'updateMode: "Initial"' not in captured["manifest"]


def test_apply_vpa_dry_run_does_not_call_kubectl(monkeypatch):
    monkeypatch.setattr(scale, "vpa_crd_installed", lambda: True)
    with patch("compute_agent.scale.subprocess.run") as mock_run:
        result = scale.apply_recommendation_only_vpa("housing-ecosystem-api", dry_run=True)
    mock_run.assert_not_called()
    assert result.dry_run is True


# --- scale.py: node moves are a no-op until a cheap node pool is configured -

def test_move_to_cheaper_nodes_skips_when_not_configured():
    with patch("compute_agent.scale.subprocess.run") as mock_run:
        result = scale.move_to_cheaper_nodes("housing-ecosystem-scheduler", None, None, dry_run=False)
    mock_run.assert_not_called()
    assert result.success is True
    assert "not configured" in result.detail or "no known cheaper node pool" in result.detail


def test_move_to_cheaper_nodes_dry_run_does_not_call_kubectl():
    with patch("compute_agent.scale.subprocess.run") as mock_run:
        result = scale.move_to_cheaper_nodes("housing-ecosystem-scheduler", "cloud.provider/pool", "spot", dry_run=True)
    mock_run.assert_not_called()
    assert result.dry_run is True
