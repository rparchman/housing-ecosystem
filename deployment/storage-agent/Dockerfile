# Unlike monitor-agent/compute-agent, this one does NOT install kubectl —
# storage_agent never talks to the Kubernetes API (no pods/deployments to
# touch; see storage_agent/config.py's module docstring). It only talks
# to Postgres (api.db, reused), the local filesystem, optionally S3
# (boto3, in requirements.txt), and optionally the GitHub issues API
# (monitor_agent.actions, reused).
#
# STORAGE_ARCHIVE_DIR (default /app/data/archive) is a plain path inside
# this image's writable layer — see storage_agent/main.py's module
# docstring for the explicit disclosure that this is NOT a mounted
# PersistentVolume today, so archives don't survive a pod restart until
# one is provisioned.
FROM python:3.11-slim

WORKDIR /app

# county_agent/ is present only for tiles.py's invalidate_cache(), reused
# by cleanup.py rather than reimplemented. api/ is present only for
# api.db's connection pool. monitor_agent/ is present only for
# actions.py's create_github_issue, reused by main.py.
COPY storage_agent /app/storage_agent
COPY api /app/api
COPY county_agent /app/county_agent
COPY monitor_agent /app/monitor_agent
COPY pipeline /app/pipeline
COPY deployment/storage-agent/gunicorn_conf.py /app/gunicorn_conf.py
COPY deployment/storage-agent/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn_conf.py", "storage_agent.main:app"]
