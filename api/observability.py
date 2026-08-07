"""
Structured logging, request correlation IDs, and metrics.

Every service in this repo previously used Python's default logging: plain
text to stdout with no request context. That is survivable in development and
close to useless in production - when a land bank calls to say "my approval
failed around 2pm", plain text gives you no way to isolate that one request
out of thousands, and log aggregators can only regex-match at you.

Three things here, all dependency-free:

1. JSON log records, so Loki/CloudWatch/Datadog can filter on fields.
2. A request id per HTTP request, attached to every log line emitted while
   handling it and returned in the X-Request-ID response header. That header
   is the thing you ask a caller to read back to you.
3. Prometheus-format metrics.

Metrics are deliberately hand-rolled rather than pulled from
prometheus-fastapi-instrumentator. The output format is a stable, documented
text protocol, this is under a hundred lines, and it avoids adding a
dependency that has to install cleanly in an air-gapped or
restricted-registry deployment. Swapping to the library later means deleting
this and mounting theirs.

CAVEAT, same as api/rate_limit.py: these counters live in one process.
gunicorn runs 4 workers and the HPA can add pods, so /metrics reports what
THIS worker has seen. Prometheus scraping every pod and summing is the
correct topology; just don't read a single scrape as a global total.
"""
import json
import logging
import os
import sys
import time
import uuid
from collections import defaultdict
from contextvars import ContextVar
from threading import Lock

from starlette.datastructures import MutableHeaders

# Set per request, readable from anywhere in the call stack without threading
# it through every function signature. ContextVar (not thread-local) because
# this is an async application and a single thread interleaves many requests.
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

SERVICE_NAME = os.environ.get("SERVICE_NAME", "housing-api")

# Fields already on a LogRecord that shouldn't be copied into `extra`.
_RESERVED = {
    "args", "asctime", "created", "exc_info", "exc_text", "filename",
    "funcName", "levelname", "levelno", "lineno", "module", "msecs",
    "message", "msg", "name", "pathname", "process", "processName",
    "relativeCreated", "stack_info", "thread", "threadName", "taskName",
}


class JsonFormatter(logging.Formatter):
    """Renders a LogRecord as a single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "service": SERVICE_NAME,
            "request_id": request_id_var.get(),
            "message": record.getMessage(),
        }

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        # Anything passed as logger.info("...", extra={"parcel_id": x})
        # becomes a top-level queryable field rather than being lost.
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                try:
                    json.dumps(value)
                    payload[key] = value
                except (TypeError, ValueError):
                    payload[key] = repr(value)

        return json.dumps(payload, default=str)


def configure_logging() -> None:
    """
    Installs the JSON formatter on the root logger.

    LOG_FORMAT=text keeps human-readable output for local development, where
    JSON in a terminal is genuinely harder to read. Default is json so a
    deployment gets structured logs without having to remember a setting.
    """
    level = getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)

    if os.environ.get("LOG_FORMAT", "json").lower() == "text":
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-8s [%(name)s] %(message)s"))
    else:
        handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers.clear()  # uvicorn installs its own; replace rather than duplicate
    root.addHandler(handler)
    root.setLevel(level)

    # uvicorn's access log duplicates what the middleware below records, with
    # none of the request id or timing. Silence it and keep one source.
    logging.getLogger("uvicorn.access").handlers.clear()
    logging.getLogger("uvicorn.access").propagate = False


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

# Seconds. Chosen around what actually matters for this API: sub-100ms is
# healthy for the indexed parcel queries, ~1s means something is scanning,
# and the 10s bucket catches the map-points endpoint hauling thousands of
# polygons before a user gives up on it.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


class Metrics:
    def __init__(self) -> None:
        self._lock = Lock()
        self.requests = defaultdict(int)          # (method, path, status) -> count
        self.exceptions = defaultdict(int)        # (method, path) -> count
        self.latency_buckets = defaultdict(int)   # (method, path, le) -> count
        self.latency_sum = defaultdict(float)     # (method, path) -> seconds
        self.latency_count = defaultdict(int)     # (method, path) -> count

    def observe(self, method: str, path: str, status: int, seconds: float) -> None:
        with self._lock:
            self.requests[(method, path, status)] += 1
            self.latency_sum[(method, path)] += seconds
            self.latency_count[(method, path)] += 1
            for bucket in LATENCY_BUCKETS:
                if seconds <= bucket:
                    self.latency_buckets[(method, path, bucket)] += 1

    def observe_exception(self, method: str, path: str) -> None:
        with self._lock:
            self.exceptions[(method, path)] += 1

    def render(self) -> str:
        """Prometheus text exposition format."""
        out = []
        with self._lock:
            out.append("# HELP http_requests_total Total HTTP requests.")
            out.append("# TYPE http_requests_total counter")
            for (method, path, status), count in sorted(self.requests.items()):
                out.append(
                    f'http_requests_total{{method="{method}",path="{_esc(path)}",status="{status}"}} {count}'
                )

            out.append("# HELP http_unhandled_exceptions_total Requests that raised an unhandled exception.")
            out.append("# TYPE http_unhandled_exceptions_total counter")
            for (method, path), count in sorted(self.exceptions.items()):
                out.append(
                    f'http_unhandled_exceptions_total{{method="{method}",path="{_esc(path)}"}} {count}'
                )

            out.append("# HELP http_request_duration_seconds Request latency.")
            out.append("# TYPE http_request_duration_seconds histogram")
            for (method, path) in sorted(self.latency_count):
                labels = f'method="{method}",path="{_esc(path)}"'
                cumulative = 0
                for bucket in LATENCY_BUCKETS:
                    cumulative = self.latency_buckets.get((method, path, bucket), 0)
                    out.append(
                        f'http_request_duration_seconds_bucket{{{labels},le="{bucket}"}} {cumulative}'
                    )
                total = self.latency_count[(method, path)]
                out.append(f'http_request_duration_seconds_bucket{{{labels},le="+Inf"}} {total}')
                out.append(f'http_request_duration_seconds_sum{{{labels}}} {self.latency_sum[(method, path)]:.6f}')
                out.append(f'http_request_duration_seconds_count{{{labels}}} {total}')

        return "\n".join(out) + "\n"


def _esc(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


metrics = Metrics()


class RequestContextMiddleware:
    """
    Assigns a request id, times the request, logs it, records metrics.

    Written as pure ASGI rather than subclassing BaseHTTPMiddleware, and that
    is not a style preference. BaseHTTPMiddleware runs the downstream app in
    a separate anyio task, so it never observes the router's
    `scope.update(child_scope)` that records which route matched. Every
    request therefore got labelled path="unmatched" - fine for the two
    endpoints registered directly on the app, useless for everything mounted
    under a prefix, which is the entire API.

    Pure ASGI passes the same scope dict straight down, so by the time the
    call returns, scope["route"] is populated.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        # Lifespan and websocket traffic aren't HTTP requests; pass through
        # untouched rather than recording meaningless metrics for them.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Honour an inbound X-Request-ID so a trace survives across the
        # ingress and any future service-to-service call, rather than each
        # hop inventing its own id for the same user action.
        incoming = None
        for key, value in scope.get("headers") or []:
            if key == b"x-request-id":
                incoming = value.decode("latin-1")
                break

        request_id = incoming or uuid.uuid4().hex
        token = request_id_var.set(request_id)

        logger = logging.getLogger("api.request")
        method = scope.get("method", "GET")
        started = time.perf_counter()
        status_code = 500  # assume the worst until the response start says otherwise

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            elapsed = time.perf_counter() - started
            path = _route_template(scope)
            metrics.observe_exception(method, path)
            metrics.observe(method, path, 500, elapsed)
            logger.exception(
                "request failed",
                extra={"method": method, "path": path, "duration_ms": round(elapsed * 1000, 2)},
            )
            raise
        else:
            elapsed = time.perf_counter() - started
            path = _route_template(scope)
            metrics.observe(method, path, status_code, elapsed)

            # 5xx is an error; 4xx is a client mistake and shouldn't page anyone.
            level = logging.ERROR if status_code >= 500 else logging.INFO
            client = scope.get("client")
            logger.log(
                level,
                "request",
                extra={
                    "method": method,
                    "path": path,
                    "status": status_code,
                    "duration_ms": round(elapsed * 1000, 2),
                    "client": client[0] if client else None,
                },
            )
        finally:
            request_id_var.reset(token)


def _route_template(scope) -> str:
    """
    The matched route pattern ("/parcels/{parcel_id}"), not the raw URL.

    This is the difference between a usable metric and an unusable one: with
    3,989 parcels, labelling by raw path would create a distinct time series
    per parcel id and exhaust Prometheus' memory. Same reasoning applies to
    the log field - grouping by template is what makes "which endpoint is
    slow" answerable at all.

    Reconstructed from scope["path"] and scope["path_params"] rather than
    read off scope["route"].path. Measured against Starlette 1.3.1 (see the
    probe in this repo's history), route.path is relative to the router the
    route was included on, NOT the full path:

        GET /parcels        -> APIRoute(path='')            <- empty string
        GET /parcels/{id}   -> APIRoute(path='/{item_id}')  <- prefix missing

    Both are wrong to use as a label. The empty string is falsy, so every
    listing endpoint reported "unmatched"; and '/{item_id}' would collide
    across every router that has a detail route.

    Substituting param VALUES back out of the real path sidesteps all of it
    and yields the full template. Matching is segment-exact rather than
    substring, so a parcel id that happens to appear inside a static segment
    can't corrupt the label.
    """
    if scope.get("route") is None and scope.get("endpoint") is None:
        # Nothing matched: a genuine 404, worth graphing as its own bucket.
        return "unmatched"

    path = scope.get("path") or "/"
    params = scope.get("path_params") or {}
    if not params:
        # No path params means the URL is already the template, and already
        # bounded in cardinality by the number of routes.
        return path

    value_to_name = {str(value): name for name, value in params.items()}
    segments = [
        "{" + value_to_name[segment] + "}" if segment in value_to_name else segment
        for segment in path.split("/")
    ]
    return "/".join(segments)
