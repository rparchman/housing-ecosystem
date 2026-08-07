# No kubectl — procurement_agent never talks to the Kubernetes API (only
# Postgres via api.db, the local filesystem, GitHub issues via
# monitor_agent.actions, and Slack/email via pipeline.utils.alert_service
# — all reused, not reimplemented).
FROM python:3.11-slim

WORKDIR /app

COPY procurement_agent /app/procurement_agent
COPY api /app/api
COPY monitor_agent /app/monitor_agent
COPY pipeline /app/pipeline
COPY deployment/procurement-agent/gunicorn_conf.py /app/gunicorn_conf.py
COPY deployment/procurement-agent/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn_conf.py", "procurement_agent.main:app"]
