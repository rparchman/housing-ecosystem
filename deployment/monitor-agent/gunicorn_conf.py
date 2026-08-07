# Deliberately 1, for a stronger reason than county-agent's single-worker
# rationale: this service starts an in-process APScheduler
# BackgroundScheduler on startup (monitor_agent/main.py) AND keeps
# CooldownTracker state in plain process memory (monitor_agent/cooldown.py).
# With >1 gunicorn worker, EACH worker process would run its own
# independent scheduler loop and its own independent cooldown state —
# meaning every check would run N times per interval (once per worker,
# duplicate alerts/GitHub-issue-attempts) AND the cooldown guard that's
# supposed to prevent flapping restarts/scales would be silently
# bypassed, since worker A's cooldown record is invisible to worker B.
# That would defeat the exact safety mechanism this agent depends on, so
# workers = 1 here is not just an optimization, it's load-bearing.
workers = 1
worker_class = "uvicorn.workers.UvicornWorker"
bind = "0.0.0.0:8000"
timeout = 60
keepalive = 5
loglevel = "info"
