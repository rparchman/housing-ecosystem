# No kubectl — marketing_agent never talks to the Kubernetes API (only
# Postgres via api.db, and SMTP directly via marketing_agent/email.py).
FROM python:3.11-slim

WORKDIR /app

COPY marketing_agent /app/marketing_agent
COPY api /app/api
COPY deployment/marketing-agent/gunicorn_conf.py /app/gunicorn_conf.py
COPY deployment/marketing-agent/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn_conf.py", "marketing_agent.main:app"]
