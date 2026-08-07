"""
Demo workflow seed — users, county grants, and offers in every status.

db/seed.py loads real parcel inventory but no workflow state: no users, no
dispositions, no offers. On a fresh database that leaves the admin dashboard
empty and no account to log in with, so the staff disposition workflow can't
be demonstrated at all. This script fills that gap with synthetic workflow
state layered on top of the *real* parcels seed.py loaded.

Idempotent: every demo user is upserted by email, and demo offers are
identified by a marker in applicant_email (@example.invalid) and deleted
before being recreated, so re-running gives a clean, identical starting
state. It never touches offers submitted by real accounts.

Run AFTER db/migrate.py and db/seed.py:

    $env:DATABASE_URL = "postgresql://housing:Deeznuff1@127.0.0.1:5433/housing"
    python db/seed_demo.py

Reset mid-rehearsal (e.g. after approving/closing things during a practice
run) by simply running it again.
"""
import os
import sys
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor

# Import the app's own hasher so demo passwords verify through the real
# login path — writing our own bcrypt call here would risk drifting from
# whatever api/auth.py actually uses to check them.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from api.auth import hash_password  # noqa: E402

# Everything this script creates is tagged by this email domain. RFC 2606
# reserves .invalid precisely so it can never be a real deliverable address,
# which keeps demo applicants from ever being emailed by the scheduler's
# reminder jobs.
DEMO_EMAIL_DOMAIN = "example.invalid"
DEMO_PASSWORD = "demo1234"  # local demo only — never use this anywhere real

# (email, full_name, role)
DEMO_USERS = [
    ("admin@{d}", "Avery Admin", "admin"),
    ("director@{d}", "Dana Director", "director"),
    ("staff@{d}", "Sam Staff", "staff"),
]

# Applicants who "submitted" the seeded offers.
APPLICANTS = [
    ("Marcus Webb", "marcus.webb@{d}", "313-555-0142"),
    ("Tanya Ellis", "tanya.ellis@{d}", "517-555-0198"),
    ("Rosa Delgado", "rosa.delgado@{d}", "269-555-0117"),
    ("Community Roots CDC", "contact@{d}", "313-555-0163"),
]

# Offers are spread across these states so the admin queue, the approved
# view, and a completed sale are all visible without clicking anything.
# (program, status, offer_amount_multiplier, days_until_deadline)
OFFER_SHAPES = [
    ("side_lot", "submitted", 1.0, 10),
    ("standard_sale", "submitted", 1.15, 21),
    ("side_lot", "under_review", 0.9, 5),
    ("standard_sale", "under_review", 1.25, 14),
    ("rfp", "submitted", 1.4, 30),
    ("standard_sale", "approved", 1.1, None),
    ("side_lot", "closed", 1.0, None),  # 'closed' is handled specially below
]


def get_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL env var is not set.", file=sys.stderr)
        sys.exit(1)
    return url


def upsert_users(cur) -> dict[str, dict]:
    """Create/refresh the demo cast. Returns {role: user_row}."""
    cur.execute("SELECT id, name FROM roles")
    role_ids = {r["name"]: r["id"] for r in cur.fetchall()}
    missing = {r for _, _, r in DEMO_USERS} - role_ids.keys()
    if missing:
        print(
            f"ERROR: roles {sorted(missing)} not found. Run db/migrate.py first "
            "(0002_full_schema.sql seeds the roles table).",
            file=sys.stderr,
        )
        sys.exit(1)

    users: dict[str, dict] = {}
    password_hash = hash_password(DEMO_PASSWORD)

    for email_tpl, full_name, role in DEMO_USERS:
        email = email_tpl.format(d=DEMO_EMAIL_DOMAIN)
        cur.execute(
            """
            INSERT INTO users (email, password_hash, full_name, role_id, is_active)
            VALUES (%(email)s, %(hash)s, %(name)s, %(role_id)s, true)
            ON CONFLICT (email) DO UPDATE SET
                password_hash = EXCLUDED.password_hash,
                full_name     = EXCLUDED.full_name,
                role_id       = EXCLUDED.role_id,
                is_active     = true,
                updated_at    = now()
            RETURNING id, email, full_name
            """,
            {"email": email, "hash": password_hash, "name": full_name, "role_id": role_ids[role]},
        )
        users[role] = cur.fetchone()

    return users


def top_counties(cur, limit: int = 3) -> list[str]:
    """
    The counties with the most seeded inventory. Chosen from the database
    rather than hardcoded, so this script keeps working as the scraped
    dataset changes which counties it covers.
    """
    cur.execute(
        """
        SELECT county, count(*) AS n
        FROM parcels
        WHERE county IS NOT NULL
        GROUP BY county
        ORDER BY n DESC
        LIMIT %(limit)s
        """,
        {"limit": limit},
    )
    return [r["county"] for r in cur.fetchall()]


def grant_counties(cur, users: dict, counties: list[str], admin_id: int) -> None:
    """
    Give the director and staff accounts rights to the FIRST county only.

    This is deliberate and is the whole point of the isolation demo: with
    access to exactly one county, those accounts must not be able to see or
    act on the other counties' offers. Admin gets nothing here — 'admin'
    implicitly has every county (see api/auth.user_has_county_access).
    """
    scoped_county = counties[0]
    for role in ("director", "staff"):
        cur.execute(
            """
            INSERT INTO user_county_access (user_id, county, granted_by)
            VALUES (%(user_id)s, %(county)s, %(granted_by)s)
            ON CONFLICT (user_id, county) DO NOTHING
            """,
            {"user_id": users[role]["id"], "county": scoped_county, "granted_by": admin_id},
        )


def clear_demo_offers(cur) -> int:
    """
    Remove previously seeded demo offers (and the dispositions that exist
    only to hold them), leaving anything a real account submitted alone.
    """
    cur.execute(
        """
        DELETE FROM offers
        WHERE applicant_email LIKE %(pattern)s
        RETURNING disposition_id, parcel_id
        """,
        {"pattern": f"%@{DEMO_EMAIL_DOMAIN}"},
    )
    removed = cur.fetchall()
    disposition_ids = {r["disposition_id"] for r in removed if r["disposition_id"]}
    parcel_ids = {r["parcel_id"] for r in removed if r["parcel_id"]}

    # Only drop dispositions that no longer have any offers attached, so a
    # disposition shared with a real offer survives.
    if disposition_ids:
        cur.execute(
            """
            DELETE FROM dispositions d
            WHERE d.id = ANY(%(ids)s)
              AND NOT EXISTS (SELECT 1 FROM offers o WHERE o.disposition_id = d.id)
            """,
            {"ids": list(disposition_ids)},
        )

    # Return those parcels to 'available' so re-running restores the same
    # starting state rather than accumulating sold/pending parcels.
    if parcel_ids:
        cur.execute(
            "UPDATE parcels SET status = 'available', updated_at = now() WHERE id = ANY(%(ids)s)",
            {"ids": list(parcel_ids)},
        )

    return len(removed)


def pick_parcels(cur, county: str, n: int) -> list[dict]:
    """Real, available parcels in a county — preferring ones with a photo."""
    cur.execute(
        """
        SELECT p.id, p.address, p.assessed_value, le.photo_url
        FROM parcels p
        LEFT JOIN landbank_entries le ON le.parcel_id = p.id
        WHERE lower(p.county) = lower(%(county)s)
          AND p.address IS NOT NULL
          AND p.address <> ''
        ORDER BY (le.photo_url IS NULL), p.assessed_value DESC NULLS LAST, p.id
        LIMIT %(n)s
        """,
        {"county": county, "n": n},
    )
    return cur.fetchall()


def seed_offers(cur, users: dict, counties: list[str]) -> tuple[int, int]:
    offers_made = 0
    closed_made = 0
    director_id = users["director"]["id"]

    for county in counties:
        parcels = pick_parcels(cur, county, len(OFFER_SHAPES))
        if not parcels:
            print(f"  ! no usable parcels in {county}, skipping")
            continue

        for idx, (program, status, multiplier, deadline_days) in enumerate(OFFER_SHAPES):
            if idx >= len(parcels):
                break
            parcel = parcels[idx]
            applicant_name, email_tpl, phone = APPLICANTS[idx % len(APPLICANTS)]
            applicant_email = email_tpl.format(d=DEMO_EMAIL_DOMAIN)

            base = float(parcel["assessed_value"] or 5000)
            amount = round(base * multiplier, 2)

            is_closed = status == "closed"
            offer_status = "approved" if is_closed else status
            disposition_status = (
                "closed" if is_closed else ("approved" if offer_status == "approved" else "in_review")
            )

            cur.execute(
                """
                INSERT INTO dispositions (parcel_id, type, status, initiated_by, approved_by, closed_at)
                VALUES (
                    %(parcel_id)s, %(program)s, %(disp_status)s, %(staff_id)s,
                    %(approved_by)s,
                    CASE WHEN %(is_closed)s THEN now() - interval '2 days' ELSE NULL END
                )
                RETURNING id
                """,
                {
                    "parcel_id": parcel["id"],
                    "program": program,
                    "disp_status": disposition_status,
                    "staff_id": users["staff"]["id"],
                    "approved_by": director_id if offer_status == "approved" else None,
                    "is_closed": is_closed,
                },
            )
            disposition_id = cur.fetchone()["id"]

            cur.execute(
                """
                INSERT INTO offers (
                    parcel_id, disposition_id, applicant_name, applicant_email,
                    applicant_phone, offer_amount, program, status,
                    submitted_at, decided_at, decided_by, deadline_at, notes
                )
                VALUES (
                    %(parcel_id)s, %(disposition_id)s, %(name)s, %(email)s,
                    %(phone)s, %(amount)s, %(program)s, %(status)s,
                    now() - (%(age_days)s * interval '1 day'),
                    CASE WHEN %(decided)s THEN now() - interval '3 days' ELSE NULL END,
                    CASE WHEN %(decided)s THEN %(director_id)s ELSE NULL END,
                    CASE WHEN %(deadline_days)s IS NULL THEN NULL
                         ELSE now() + (%(deadline_days)s * interval '1 day') END,
                    %(notes)s
                )
                """,
                {
                    "parcel_id": parcel["id"],
                    "disposition_id": disposition_id,
                    "name": applicant_name,
                    "email": applicant_email,
                    "phone": phone,
                    "amount": amount,
                    "program": program,
                    "status": offer_status,
                    "age_days": idx + 1,
                    "decided": offer_status == "approved",
                    "director_id": director_id,
                    "deadline_days": deadline_days,
                    "notes": f"Demo offer seeded for {county} County.",
                },
            )
            offers_made += 1

            if is_closed:
                cur.execute(
                    "UPDATE parcels SET status = 'sold', updated_at = now() WHERE id = %(id)s",
                    {"id": parcel["id"]},
                )
                closed_made += 1
            elif offer_status == "approved":
                cur.execute(
                    "UPDATE parcels SET status = 'pending_sale', updated_at = now() WHERE id = %(id)s",
                    {"id": parcel["id"]},
                )
            else:
                cur.execute(
                    "UPDATE parcels SET status = 'pending_sale', updated_at = now() WHERE id = %(id)s",
                    {"id": parcel["id"]},
                )

    return offers_made, closed_made


def main() -> None:
    conn = psycopg2.connect(get_database_url())
    conn.autocommit = False
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT count(*) AS n FROM parcels")
            if cur.fetchone()["n"] == 0:
                print(
                    "ERROR: no parcels in the database. Run db/seed.py first — this "
                    "script attaches demo offers to real seeded parcels.",
                    file=sys.stderr,
                )
                sys.exit(1)

            users = upsert_users(cur)
            counties = top_counties(cur, limit=3)
            if not counties:
                print("ERROR: no counties found in parcels.", file=sys.stderr)
                sys.exit(1)

            grant_counties(cur, users, counties, admin_id=users["admin"]["id"])
            removed = clear_demo_offers(cur)
            offers_made, closed_made = seed_offers(cur, users, counties)

        conn.commit()

        scoped = counties[0]
        print(f"Cleared {removed} previous demo offer(s).")
        print(f"Seeded {offers_made} offer(s) across {', '.join(counties)} "
              f"({closed_made} completed sale(s)).")
        print()
        print("Demo accounts (password for all: " + DEMO_PASSWORD + ")")
        for _, full_name, role in DEMO_USERS:
            email = f"{role}@{DEMO_EMAIL_DOMAIN}"
            scope = "all counties" if role == "admin" else f"{scoped} County only"
            print(f"  {role:<9} {email:<28} {full_name:<16} {scope}")
        print()
        print(f"Isolation demo: log in as director@{DEMO_EMAIL_DOMAIN} — the offer queue")
        print(f"shows only {scoped} County, even though offers exist in "
              f"{', '.join(counties[1:]) or 'other counties'}.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
