# Same reasoning as deployment/compute-agent/gunicorn_conf.py: an
# in-process APScheduler BackgroundScheduler (procurement_agent/main.py)
# with no shared state store. workers = 1 is load-bearing.
workers = 1
worker_class = "uvicorn.workers.UvicornWorker"
bind = "0.0.0.0:8000"
timeout = 120
keepalive = 5
loglevel = "info"
