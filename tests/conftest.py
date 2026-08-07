"""
Shared pytest fixtures.

The API routes talk to Postgres via api.db.get_cursor(), a context manager
around a psycopg2 connection pool. Tests don't need a real database — they
patch get_cursor with an in-memory fake cursor that records the SQL/params
it was called with and returns canned rows, so route logic (filtering,
pagination, response shape) can be verified without network/DB access.
"""
import importlib
import pkgutil
import sys
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest


@pytest.fixture(autouse=True)
def _no_real_database(monkeypatch):
    """
    Hard stop on any test reaching a real database.

    This exists because the settings-route tests silently ran against the
    live dev database for a while: their module bound get_cursor and the
    patch list below didn't know about it, so `with get_cursor()` opened a
    real connection. The tests didn't error - they read real rows, recorded
    no calls on the fake, and one of them WROTE to county_settings. A test
    that quietly mutates a real database is worse than a failing one.

    Autouse and unconditional: no unit test in this suite should ever open
    a socket. If this fires, the fix is in the discovery below, not here.
    """
    def _refuse(*args, **kwargs):
        raise AssertionError(
            "A test tried to open a REAL database connection.\n"
            "Its module almost certainly does `from api.db import get_cursor`, "
            "which binds its own module-level name that patching api.db alone "
            "does not reach.\n"
            "The patch_get_cursor fixture discovers these automatically - if "
            "this fired, the module wasn't imported at patch time. Import it "
            "in _iter_modules_binding_get_cursor()."
        )

    import psycopg2

    monkeypatch.setattr(psycopg2, "connect", _refuse)
    try:
        from psycopg2 import pool as psycopg2_pool

        monkeypatch.setattr(psycopg2_pool.ThreadedConnectionPool, "__init__", _refuse)
    except ImportError:  # pragma: no cover - psycopg2 always ships pool
        pass


class FakeCursor:
    """
    Records every execute() call and returns pre-programmed results in order.
    Configure via `fake_cursor.results = [row_for_first_execute, row_for_second_execute, ...]`
    where each entry is either a single dict (returned by fetchone()) or a
    list of dicts (returned by fetchall()).
    """

    def __init__(self):
        self.calls = []  # list of (sql, params)
        self.results = []
        self._i = 0
        # Production code reads cur.rowcount after DELETE/UPDATE (see
        # county_agent/db.mark_stale_deleted and db/seed.py), so the fake
        # has to model it. Tests that assert on a deletion count set this
        # before calling; the 0 default keeps every other test unaffected.
        self.rowcount = 0

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def _next(self):
        result = self.results[self._i] if self._i < len(self.results) else None
        self._i += 1
        return result

    def fetchone(self):
        return self._next()

    def fetchall(self):
        result = self._next()
        return result if result is not None else []


@pytest.fixture
def fake_cursor():
    return FakeCursor()


# Packages walked to find modules that bound get_cursor. Adding a new route
# module requires no change here - that is the entire point.
_PACKAGES_TO_SCAN = ("api", "county_agent")


def _iter_modules_binding_get_cursor(original):
    """
    Every already-imported module holding its own reference to the real
    get_cursor.

    `from api.db import get_cursor` copies the function object into the
    importing module's namespace. Patching api.db afterwards rebinds only
    api.db's name; the copy in api.routes.settings still points at the real
    one. That is why this has to be discovered rather than declared - the
    previous hand-maintained list covered 10 modules while 19 bind the name,
    and the nine it missed reached the live database.
    """
    for package_name in _PACKAGES_TO_SCAN:
        try:
            package = importlib.import_module(package_name)
        except ImportError:
            continue
        # Import every submodule so nothing is missed just because no test
        # has touched it yet.
        for info in pkgutil.walk_packages(package.__path__, package_name + "."):
            try:
                importlib.import_module(info.name)
            except Exception:
                # A module that cannot import cannot leak a connection.
                continue

    for module in list(sys.modules.values()):
        if module is None:
            continue
        if getattr(module, "get_cursor", None) is original:
            yield module


@pytest.fixture
def patch_get_cursor(monkeypatch, fake_cursor):
    """
    Points every binding of api.db.get_cursor at fake_cursor.

    Covers both `import api.db` users and the far more common
    `from api.db import get_cursor` users, which hold their own reference.
    """
    @contextmanager
    def _fake_get_cursor(commit=False):
        yield fake_cursor

    import api.db as db_module

    original = db_module.get_cursor
    for module in _iter_modules_binding_get_cursor(original):
        monkeypatch.setattr(module, "get_cursor", _fake_get_cursor)

    # api.db itself last: patching it first would make `original` stale and
    # the identity check above would match nothing.
    monkeypatch.setattr(db_module, "get_cursor", _fake_get_cursor)

    return fake_cursor


STAFF_USER = {"id": 1, "email": "staff@example.com", "full_name": "Staff Member", "role": "staff", "is_active": True}
DIRECTOR_USER = {"id": 2, "email": "director@example.com", "full_name": "Director", "role": "director", "is_active": True}
ADMIN_USER = {"id": 3, "email": "admin@example.com", "full_name": "Admin", "role": "admin", "is_active": True}


@pytest.fixture
def staff_user():
    return dict(STAFF_USER)


@pytest.fixture
def director_user():
    return dict(DIRECTOR_USER)
