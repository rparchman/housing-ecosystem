"""
Liveness, readiness and metrics.

Liveness and readiness are deliberately different checks, because Kubernetes
does very different things with them:

- /health (liveness): is this process alive? Must NOT touch the database.
  A liveness probe that checks Postgres will fail during a brief DB blip,
  Kubernetes will kill every API pod, and a recoverable database hiccup
  becomes a full outage. This is one of the most common ways a probe makes
  reliability worse instead of better.

- /ready (readiness): can this process serve traffic right now? This SHOULD
  check the database, because an API pod with no working connection pool has
  nothing useful to offer and should be pulled from the load balancer until
  it does - without being restarted.
"""
import logging

from fastapi import APIRouter, Response

from api.db import get_cursor
from api.observability import metrics

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health", tags=["Ops"], include_in_schema=False)
def health():
    """Liveness. No dependencies, no I/O. If the process runs, this answers."""
    return {"status": "ok"}


@router.get("/ready", tags=["Ops"], include_in_schema=False)
def ready(response: Response):
    """
    Readiness. Returns 503 when the database is unreachable so the pod is
    removed from the Service's endpoints rather than serving 500s.
    """
    try:
        with get_cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return {"status": "ready", "database": "ok"}
    except Exception as exc:
        # Don't leak connection strings or internals to an unauthenticated
        # endpoint; the detail goes to the log, where it belongs.
        logger.error("readiness check failed", exc_info=exc)
        response.status_code = 503
        return {"status": "not_ready", "database": "unavailable"}


@router.get("/metrics", tags=["Ops"], include_in_schema=False)
def prometheus_metrics():
    """
    Prometheus scrape endpoint.

    Unauthenticated on purpose - Prometheus generally scrapes without
    credentials, and this exposes only aggregate counts and latencies, no
    parcel or applicant data. If the API is ever reachable from the public
    internet rather than sitting behind the ingress, restrict this by
    NetworkPolicy at the cluster level rather than adding auth here.
    """
    return Response(content=metrics.render(), media_type="text/plain; version=0.0.4; charset=utf-8")
