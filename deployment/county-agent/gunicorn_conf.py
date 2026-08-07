# Deliberately 1, unlike deployment/api/gunicorn_conf.py's 4. county_agent/main.py
# tracks in-progress-run state (_run_in_progress, _last_run) in plain
# process memory, not a shared store — with >1 worker, each gunicorn
# worker process would have its own independent copy, so /status could
# report stale state and POST /run could start two runs "in parallel"
# from two different workers even though _run_in_progress looks like a
# single-flight guard. This is a low-traffic, CronJob-triggered internal
# service (not user-facing request volume), so trading away worker
# concurrency for that correctness guarantee is the right call here.
workers = 1
worker_class = "uvicorn.workers.UvicornWorker"
bind = "0.0.0.0:8000"
timeout = 300
keepalive = 5
loglevel = "info"
