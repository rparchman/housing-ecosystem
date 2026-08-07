"""
Import smoke test for the eight standalone agent services.

Each agent is its own FastAPI app with its own Dockerfile and Helm
Deployment - none of them is mounted into api/server.py, so nothing that
exercises the main API touches them. Four of them have no unit tests at
all, which means an import-time break (a renamed helper, a missing
dependency, a typo in a rarely-loaded module) would sit undetected until
deploy.

This does not prove an agent is correct. It proves the process would come
up rather than crash-loop, which is the cheapest useful signal available
without a Kubernetes cluster.

Safe to run: every agent starts its APScheduler in a FastAPI startup
handler, not at module scope, so importing the module does not begin any
background work or open any connection.

    python ops/check_agents.py
"""
import importlib
import sys
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

AGENTS = [
    ("cicd_agent", True),
    ("compute_agent", True),
    ("county_agent", True),
    ("monitor_agent", True),
    # No unit tests - this import check is currently their only coverage.
    ("marketing_agent", False),
    ("procurement_agent", False),
    ("risk_agent", False),
    ("storage_agent", False),
]

failures = []

print(f"{'agent':<20} {'import':<8} {'routes':<7} tests")
print("-" * 52)

for name, has_tests in AGENTS:
    try:
        module = importlib.import_module(f"{name}.main")
        app = getattr(module, "app", None)
        if app is None:
            raise AttributeError("module has no `app` - not a FastAPI service?")
        routes = len([r for r in app.routes if getattr(r, "methods", None)])
        print(f"{name:<20} {'ok':<8} {routes:<7} {'yes' if has_tests else 'NONE'}")
    except Exception as exc:
        print(f"{name:<20} {'FAIL':<8} {'-':<7} {'yes' if has_tests else 'NONE'}")
        failures.append((name, exc, traceback.format_exc()))

if failures:
    print(f"\n{len(failures)} agent(s) failed to import:\n")
    for name, exc, tb in failures:
        print(f"--- {name} ---")
        print(tb)
    sys.exit(1)

print("\nAll agents import cleanly and expose a FastAPI app.")
print("This says nothing about whether their behaviour is correct - the four")
print("marked NONE have no unit tests, so nothing verifies what they do.")
