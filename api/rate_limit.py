"""
Lightweight rate limiting for auth endpoints (login, register).

This is a per-process, in-memory sliding-window limiter. Honest caveat:
gunicorn_conf.py runs 4 workers, and in Kubernetes `autoscaling.enabled`
can add more pods on top of that — so the effective ceiling under this
implementation is roughly (limit x workers x pods), not the literal
`limit` value. That still turns "unlimited password guesses, instantly"
into "a bounded number of attempts per minute, per worker" — a real
deterrent against casual brute-forcing and credential-stuffing scripts,
just not a mathematically exact cluster-wide guarantee.

If an exact, cluster-wide limit is ever required, replace `_SlidingWindowLimiter`
with a Redis-backed version (INCR + EXPIRE, or a sorted-set sliding window) —
every call site here goes through `rate_limit(...)`, so that swap is a
one-file change, not a refactor.
"""
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status


class _SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        cutoff = now - window_seconds

        # Drop expired hits from the front of the window.
        while hits and hits[0] < cutoff:
            hits.popleft()

        if len(hits) >= limit:
            retry_after = max(1, int(window_seconds - (now - hits[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. Please wait before trying again.",
                headers={"Retry-After": str(retry_after)},
            )

        hits.append(now)


_limiter = _SlidingWindowLimiter()


def _client_key(request: Request) -> str:
    """
    Prefer X-Forwarded-For's original-client entry when present (set by the
    nginx ingress in front of the API pod in Kubernetes — see
    helm/housing-ecosystem/templates/ingress.yaml) and fall back to the
    direct socket peer for local docker-compose use, where the API is hit
    directly with no proxy in front of it.

    This trusts X-Forwarded-For, which is only safe because the ingress is
    the sole entry point and overwrites/appends to that header itself —
    if the API is ever exposed directly (bypassing the ingress), this
    becomes spoofable and should be revisited.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(bucket: str, limit: int, window_seconds: int):
    """
    FastAPI dependency factory. Limits requests per client IP, scoped to
    `bucket` so different endpoints don't share one counter.

    Usage:
        @router.post("/login", dependencies=[Depends(rate_limit("login", limit=5, window_seconds=60))])
    """

    def _check(request: Request) -> None:
        _limiter.check(f"{bucket}:{_client_key(request)}", limit, window_seconds)

    return _check
