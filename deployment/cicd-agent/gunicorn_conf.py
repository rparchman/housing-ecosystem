# 2 workers (unlike county-agent's deliberate 1) — cicd_agent/main.py
# keeps no in-process run-state across requests (every endpoint reads
# current state fresh from helm/kubectl each call), so there's no
# cross-worker consistency problem to avoid here. 2 workers means
# GET /health and GET /status can still respond while a long POST /deploy
# (blocking, can run several minutes with --wait) is in flight on the
# other worker.
workers = 2
worker_class = "uvicorn.workers.UvicornWorker"
bind = "0.0.0.0:8000"
# Above helm_upgrade's own internal subprocess timeout (420s in
# cicd_agent/helm.py) plus buffer, since POST /deploy is synchronous and
# must not be killed by gunicorn mid-deploy.
timeout = 480
keepalive = 5
loglevel = "info"
