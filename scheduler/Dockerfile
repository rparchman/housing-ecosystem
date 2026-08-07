FROM python:3.11-slim

WORKDIR /app

# Copy scheduler service (scheduler_service.py + reminder_jobs.py)
COPY scheduler /app/scheduler

# Copy pipeline directory (correct path at repo root)
COPY pipeline /app/pipeline

# Reminder jobs (offer deadlines, inspection reminders, doc expiration,
# monthly report) query Postgres directly via api/db.py.
COPY api /app/api

# Copy requirements
COPY scheduler/requirements.txt /app/requirements.txt

# Install dependencies
RUN pip install --no-cache-dir -r /app/requirements.txt

# PYTHONPATH=/app so `pipeline.*` and `api.*` resolve as top-level packages
# regardless of cwd; scheduler_service.py's own directory (/app/scheduler)
# is added to sys.path automatically by Python when run this way, so
# reminder_jobs.py (a sibling module) can be imported as a flat
# `from reminder_jobs import ...` — no scheduler/__init__.py needed.
ENV PYTHONPATH=/app

CMD ["python", "scheduler/scheduler_service.py"]
