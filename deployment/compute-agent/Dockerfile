# Same base pattern as deployment/monitor-agent/Dockerfile. Installs
# kubectl only (patch hpa / patch deployment / apply VPA — no helm, no
# git). Also bundles the Helm chart's values*.yaml files themselves
# (compute_agent/analyze.py:read_configured_resources reads them
# directly as the "configured" baseline for its comparisons, the same
# way cicd_agent's Dockerfile bundles the chart for its own dry-run
# validation) — NOT because this agent renders or applies the chart,
# only because it needs the plain YAML values as data.
#
# Disclosure: same as deployment/cicd-agent and deployment/monitor-agent
# — the kubectl install command is the current official method, not
# build-tested end-to-end in this sandbox (no outbound network access
# here to verify).
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl" \
    && install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl \
    && rm kubectl

# api/ is present only for api.db's connection pool (reused, not
# duplicated — same pattern county_agent already established).
# cicd_agent/ is present only for k8s.py's wait_for_rollout (reused by
# scale.py's move_to_cheaper_nodes). monitor_agent/ is present for
# metrics.py's Prometheus client (reused by analyze.py) and actions.py's
# create_github_issue (reused by main.py) — this agent deliberately does
# not reimplement either.
COPY compute_agent /app/compute_agent
COPY api /app/api
COPY cicd_agent /app/cicd_agent
COPY monitor_agent /app/monitor_agent
COPY pipeline /app/pipeline
COPY helm/housing-ecosystem /app/helm/housing-ecosystem
COPY deployment/compute-agent/gunicorn_conf.py /app/gunicorn_conf.py
COPY deployment/compute-agent/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn_conf.py", "compute_agent.main:app"]
