# Same base pattern as deployment/api/Dockerfile and
# deployment/county-agent/Dockerfile (python:3.11-slim, explicit COPY of
# only what's needed, dedicated requirements.txt) — this one additionally
# installs the `helm` and `kubectl` CLIs, since cicd_agent/helm.py and
# cicd_agent/k8s.py shell out to them directly rather than using a
# Python Kubernetes client library (matches how the existing CI workflow
# already does deploys — subprocess-driven CLI calls, not a client SDK —
# so this doesn't introduce a second, inconsistent way of talking to the
# cluster).
#
# Disclosure: the curl-based install commands below are the exact,
# current official install methods documented by Kubernetes and Helm
# respectively — this hasn't been build-tested end-to-end in this
# sandbox (no outbound network access to verify a real image build here;
# same limitation noted elsewhere this session for anything requiring
# external network access). Worth a real `docker build` smoke test in
# your own environment before this ships.
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

# kubectl — official install method (https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/)
RUN curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl" \
    && install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl \
    && rm kubectl

# helm — official install script (https://helm.sh/docs/intro/install/)
RUN curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

# cicd_agent/git.py shells out to `git diff` — needs the actual chart/repo
# checked out at runtime (mounted or COPY'd) to operate on, same as any
# CI runner. git.py itself is used against the CI runner's own checkout
# when this service's logic runs as a library import from CI (the more
# common path); when run as this standalone service, whatever calls
# POST /validate is responsible for making sure a checkout is present in
# the container (e.g. an initContainer or shared volume) — not assumed
# baked into this image, since the whole point is validating whatever
# commit triggered the run, not a fixed image-build-time snapshot.
# Whole-directory COPY, matching deployment/api/Dockerfile and
# scheduler/Dockerfile's existing pattern, rather than cherry-picking
# individual files — pipeline/utils/ has no __init__.py (confirmed by
# checking before writing this; it works as an implicit namespace
# package, same as it already does for scheduler/scheduler_service.py's
# identical AlertService import), so copying it file-by-file would have
# been one missing-file build failure away from breaking.
COPY cicd_agent /app/cicd_agent
COPY pipeline /app/pipeline
COPY county_agent /app/county_agent
COPY helm/housing-ecosystem /app/helm/housing-ecosystem
COPY deployment/cicd-agent/gunicorn_conf.py /app/gunicorn_conf.py
COPY deployment/cicd-agent/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn_conf.py", "cicd_agent.main:app"]
