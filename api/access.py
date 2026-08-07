"""
Shared per-parcel authorization.

Role alone is not sufficient anywhere in this API. 'staff' and 'director' are
statewide role NAMES, but a Genesee staff member must not be able to schedule
an inspection, log a violation, or attach a document to a Wayne parcel. Every
mutating parcel-scoped route has to check the parcel's actual county against
the caller's grants (user_county_access, db/migrations/0006).

This lives in its own module rather than in a route file because four routers
now need it (offers, inspections, violations, documents). When it was a
private helper inside offers.py the obvious thing for a new route to do was
reimplement it slightly differently, and a subtly weaker copy is how
multi-tenancy leaks start.
"""
from fastapi import HTTPException


def assert_parcel_county_access(cur, parcel_id: str, current_user: dict) -> str:
    """
    Authorize `current_user` to act on `parcel_id`, and return its county.

    Raises 404 if the parcel doesn't exist, 403 if the caller has no grant
    for its county. 'admin' bypasses the grant check (admins implicitly hold
    every county) but still gets the 404.

    Takes the caller's open cursor deliberately: the check then runs on the
    same connection and transaction as the mutation it guards, instead of
    checking out a second pooled connection mid-write.
    """
    cur.execute("SELECT county FROM parcels WHERE id = %(id)s", {"id": parcel_id})
    row = cur.fetchone()
    if row is None:
        raise HTTPException(404, "Parcel not found")

    county = row["county"]
    if current_user["role"] == "admin":
        return county

    cur.execute(
        """
        SELECT 1 FROM user_county_access
        WHERE user_id = %(user_id)s AND lower(county) = lower(%(county)s)
        """,
        {"user_id": current_user["id"], "county": county},
    )
    if cur.fetchone() is None:
        raise HTTPException(403, f"You don't have county rights for '{county}'")
    return county


def scope_filter_to_granted_counties(cur, current_user: dict, county: str | None):
    """
    Builds a (sql_fragment, params) pair restricting a listing query to the
    counties this user may see, for routes that join to `parcels p`.

    Returns (None, None) when the caller is an admin with no explicit county
    filter, meaning "no restriction". Returns ("FALSE", {}) when a non-admin
    has no grants at all — fail closed, so a listing endpoint can never
    default to statewide just because a query parameter was omitted.
    """
    if county:
        if current_user["role"] != "admin":
            cur.execute(
                """
                SELECT 1 FROM user_county_access
                WHERE user_id = %(user_id)s AND lower(county) = lower(%(county)s)
                """,
                {"user_id": current_user["id"], "county": county},
            )
            if cur.fetchone() is None:
                raise HTTPException(403, f"You don't have county rights for '{county}'")
        return "lower(p.county) = lower(%(county)s)", {"county": county}

    if current_user["role"] == "admin":
        return None, None

    cur.execute(
        "SELECT county FROM user_county_access WHERE user_id = %(user_id)s",
        {"user_id": current_user["id"]},
    )
    granted = [r["county"].lower() for r in cur.fetchall()]
    if not granted:
        return "FALSE", {}
    return "lower(p.county) = ANY(%(counties)s)", {"counties": granted}
