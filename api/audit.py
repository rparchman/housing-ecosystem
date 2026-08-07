"""
Audit logging helper. Call this from any route that creates/updates/deletes
something sensitive (parcels, offers, dispositions, users). See
api/routes/offers.py and api/routes/acquisitions.py for usage examples —
the same pattern should be applied to every other mutating endpoint as it's
built out.
"""
import json
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from api.db import get_cursor


def _json_default(value):
    """
    RealDictCursor rows commonly contain date/datetime/Decimal values (dates,
    money, timestamps) that json.dumps can't serialize by default.
    """
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def record(
    action: str,
    entity_type: str,
    entity_id: str,
    actor_user_id: Optional[int] = None,
    before: Optional[dict] = None,
    after: Optional[dict] = None,
) -> None:
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO audit_log (actor_user_id, action, entity_type, entity_id, before, after)
            VALUES (%(actor_user_id)s, %(action)s, %(entity_type)s, %(entity_id)s, %(before)s, %(after)s)
            """,
            {
                "actor_user_id": actor_user_id,
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "before": json.dumps(before, default=_json_default) if before is not None else None,
                "after": json.dumps(after, default=_json_default) if after is not None else None,
            },
        )
