# Same base pattern as deployment/county-agent/Dockerfile and
# deployment/cicd-agent/Dockerfile (python:3.11-slim, whole-directory COPY
# of only what's needed). Installs kubectl only — no helm, no git — since
# monitor_agent/actions.py shells out to `kubectl rollout restart` /
# `kubectl scale` directly and reuses cicd_agent/k8s.py's
# wait_for_rollout()/get_pod_summary() for verification rather than
# reimplementing rollout-status polling a third time in this repo.
#
# Disclosure: same as deployment/cicd-agent/Dockerfile — the kubectl
# install command is the current official method, not build-tested
# end-to-end in this sandbox (no outbound network access here to verify).
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# kubectl — official install method (https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/)
RUN curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl" \
    && install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl \
    && rm kubectl

# cicd_agent is present only for its k8s.py module (wait_for_rollout,
# get_pod_summary, KubectlError, RolloutStatus) — reused, not duplicated.
# pipeline/ is needed for pipeline.utils.alert_service.AlertService, the
# same shared Slack+email client scheduler/, county_agent/, and
# cicd_agent/ already use.
COPY monitor_agent /app/monitor_agent
COPY cicd_agent /app/cicd_agent
COPY pipeline /app/pipeline
COPY deployment/monitor-agent/gunicorn_conf.py /app/gunicorn_conf.py
COPY deployment/monitor-agent/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn_conf.py", "monitor_agent.main:app"]
