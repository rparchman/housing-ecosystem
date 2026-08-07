"""
One-time bootstrap: promote an existing user directly in the database.

PUT /auth/users/{id}/role (api/routes/auth.py) is the normal way to change
a user's role, but it's admin-only — and self-registration always assigns
the 'public' role, so there's no way to create the very first admin account
through the running app. Run this once, directly against the database, to
create that first admin. After that, use the API (or the admin dashboard)
for everyone else.

The user must already exist (register through the app first, then run
this to promote that account).

Usage:
    DATABASE_URL=postgresql://user:pass@localhost:5432/housing \\
        python3 db/promote_user.py you@example.com admin

Or inside the running api container:
    docker compose exec api python db/promote_user.py you@example.com admin
"""
import os
import sys

import psycopg2
from psycopg2.extras import RealDictCursor

VALID_ROLES = ("public", "staff", "director", "admin")


def get_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL env var is not set.", file=sys.stderr)
        sys.exit(1)
    return url


def promote(email: str, role: str) -> None:
    if role not in VALID_ROLES:
        print(f"ERROR: '{role}' is not a valid role. Must be one of: {', '.join(VALID_ROLES)}", file=sys.stderr)
        sys.exit(1)

    conn = psycopg2.connect(get_database_url())
    conn.autocommit = False
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id FROM roles WHERE name = %(role)s", {"role": role})
            role_row = cur.fetchone()
            if role_row is None:
                print(f"ERROR: role '{role}' not found in the roles table — run db/migrate.py first.", file=sys.stderr)
                sys.exit(1)

            cur.execute(
                """
                UPDATE users SET role_id = %(role_id)s
                WHERE lower(email) = lower(%(email)s)
                RETURNING id, email
                """,
                {"role_id": role_row["id"], "email": email},
            )
            row = cur.fetchone()
            if row is None:
                print(
                    f"ERROR: no user with email '{email}' found. Register that account through "
                    "the app first (POST /auth/register / the Register page), then re-run this script.",
                    file=sys.stderr,
                )
                conn.rollback()
                sys.exit(1)

        conn.commit()
        print(f"OK: {row['email']} (id={row['id']}) is now '{role}'.")
    finally:
        conn.close()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: python3 {sys.argv[0]} <email> <role>", file=sys.stderr)
        print(f"  role must be one of: {', '.join(VALID_ROLES)}", file=sys.stderr)
        sys.exit(1)

    promote(sys.argv[1], sys.argv[2])
