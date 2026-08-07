# Bundles a wider slice of the repo than any other agent's image on
# purpose: risk_agent/scan.py scans THIS repo's own Helm chart and every
# other agent's Dockerfile/requirements.txt (see risk_agent/config.py's
# module docstring) — it needs those files physically present to read
# them, the same reason cicd_agent's image bundles the chart for its own
# `helm template` dry-run validation.
#
# helm CLI only — no kubectl. scan.py only ever calls `helm template`
# (pure local rendering, no cluster contact), never anything that talks
# to a live Kubernetes API.
#
# Disclosure: same as deployment/cicd-agent/Dockerfile — the helm
# install script is the current official method, not build-tested
# end-to-end in this sandbox (no outbound network access here to
# verify).
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

# monitor_agent/ is present only for actions.py's create_github_issue,
# reused by report.py rather than reimplemented.
COPY risk_agent /app/risk_agent
COPY monitor_agent /app/monitor_agent
COPY helm/housing-ecosystem /app/helm/housing-ecosystem
COPY deployment /app/deployment
COPY deployment/risk-agent/gunicorn_conf.py /app/gunicorn_conf.py
COPY deployment/risk-agent/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn_conf.py", "risk_agent.main:app"]
