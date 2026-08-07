# Same reasoning as deployment/compute-agent/gunicorn_conf.py: an
# in-process APScheduler BackgroundScheduler (storage_agent/main.py) with
# no shared state store. workers = 1 is load-bearing — more than one
# worker would mean the daily cycle (and any dry_run-gated deletions)
# running once per worker.
workers = 1
worker_class = "uvicorn.workers.UvicornWorker"
bind = "0.0.0.0:8000"
timeout = 120
keepalive = 5
loglevel = "info"
