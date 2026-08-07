"""
Retry-with-backoff — genuinely new to this codebase.

A repo-wide audit (see docs/compliance-audit-2026-08-05.md-adjacent
investigation) found zero retry/backoff logic anywhere in pipeline/ or
scheduler/: every existing fetcher (pipeline/ingestion/gis_fetcher.py,
pipeline/scrapers/base_scraper.py, pipeline/utils/arcgis.py) catches a
broad Exception on the first failure and returns an empty/None fallback
immediately. That's fine for a one-off manual scrape, but wrong for an
agent meant to run unattended on a schedule — a single transient DNS
blip or a county server's momentary 502 shouldn't skip an entire
county's update until the next scheduled run.

This module is deliberately small and dependency-free (no `tenacity`)
so it doesn't add a new external dependency for one decorator.
"""
import logging
import random
import time
from functools import wraps
from typing import Callable, Tuple, Type

logger = logging.getLogger(__name__)


def retry(
    *,
    attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exceptions: Tuple[Type[BaseException], ...] = (Exception,),
    sleep_fn: Callable[[float], None] = time.sleep,
):
    """
    Decorator: retries the wrapped call up to `attempts` times on any of
    `exceptions`, with exponential backoff + full jitter between tries
    (delay = random.uniform(0, min(max_delay, base_delay * 2**attempt))).
    Re-raises the last exception if every attempt fails.

    `sleep_fn` is injectable so tests can run this at full speed without
    monkeypatching the global time.sleep.
    """

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            last_exc: BaseException | None = None
            for attempt in range(1, attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except exceptions as e:
                    last_exc = e
                    if attempt == attempts:
                        logger.warning(
                            "%s: attempt %d/%d failed, giving up: %s",
                            fn.__qualname__, attempt, attempts, e,
                        )
                        break
                    delay = random.uniform(0, min(max_delay, base_delay * (2 ** (attempt - 1))))
                    logger.info(
                        "%s: attempt %d/%d failed (%s), retrying in %.2fs",
                        fn.__qualname__, attempt, attempts, e, delay,
                    )
                    sleep_fn(delay)
            assert last_exc is not None
            raise last_exc

        return wrapper

    return decorator
