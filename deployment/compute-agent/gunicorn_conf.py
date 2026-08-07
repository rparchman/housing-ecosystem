# Same reasoning as deployment/monitor-agent/gunicorn_conf.py: this
# service runs an in-process APScheduler BackgroundScheduler
# (compute_agent/main.py) with no shared state store. More than one
# worker would mean the daily analysis running once per worker
# (duplicate alerts/GitHub-issue attempts, duplicate VPA
# apply/node-move calls) — workers = 1 is load-bearing, not incidental.
workers = 1
worker_class = "uvicorn.workers.UvicornWorker"
bind = "0.0.0.0:8000"
timeout = 120
keepalive = 5
loglevel = "info"
