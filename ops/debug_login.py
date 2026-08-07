"""
Reproduce POST /auth/login step by step, outside HTTP, printing a real
traceback at whichever step actually fails.

Exists because the 500 from /auth/login is opaque from the client side:
PowerShell's Invoke-RestMethod discards the response body, and FastAPI
returns a bare "Internal Server Error" for any unhandled exception, so the
symptom looks identical whether the cause is the database, password
verification, or JWT signing. Each of those lives in a different library.
Guessing between them costs a round trip per guess; this costs one.

    python ops/debug_login.py [email] [password]

Defaults to the demo admin seeded by db/seed_demo.py.
"""
import os
import sys
import traceback
from pathlib import Path

# Python puts the SCRIPT's directory on sys.path, not the directory you ran
# it from - so `python ops/debug_login.py` sees ops/, and `import api` fails
# no matter what the cwd is. pytest and uvicorn both hide this (pytest adds
# rootdir, uvicorn is invoked as `uvicorn api.server:app` from the root), so
# a standalone script in a subdirectory is the one place it bites.
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

EMAIL = sys.argv[1] if len(sys.argv) > 1 else "admin@example.invalid"
PASSWORD = sys.argv[2] if len(sys.argv) > 2 else "demo1234"


def step(label, fn):
    """Run one stage, print its result, and stop at the first failure."""
    print(f"\n--- {label} ---")
    try:
        result = fn()
    except Exception:
        print("FAILED:")
        traceback.print_exc()
        sys.exit(1)
    print("ok:", result)
    return result


print("python    :", sys.version.split()[0])
print("cwd       :", os.getcwd())
# Presence only. Printing a signing key to a terminal that gets pasted into
# a chat window is how a local-only secret stops being local-only.
print("JWT_SECRET:", "set" if os.environ.get("JWT_SECRET") else "MISSING")
print("DATABASE_URL:", "set" if os.environ.get("DATABASE_URL") else "MISSING")

step("import api.auth", lambda: __import__("api.auth", fromlist=["*"]) and "imported")

from api.auth import (  # noqa: E402  (deliberate: import must follow load_dotenv)
    create_access_token,
    get_user_by_email,
    verify_password,
)

import bcrypt  # noqa: E402

print("bcrypt    :", getattr(bcrypt, "__version__", "unknown"))
try:
    import passlib

    print("passlib   :", passlib.__version__, "(no longer used - safe to uninstall)")
except ImportError:
    print("passlib   : not installed (correct)")

user = step(f"look up {EMAIL} (exercises the DB pool)",
            lambda: get_user_by_email(EMAIL))

if user is None:
    print(f"\nNo such user. Run: python db/seed_demo.py")
    sys.exit(1)

print("   id/role/active:", user["id"], user["role"], user["is_active"])
print("   hash prefix   :", str(user["password_hash"])[:7])

step("verify password (bcrypt, called directly)",
     lambda: verify_password(PASSWORD, user["password_hash"]))

step("mint JWT (python-jose, needs JWT_SECRET)",
     lambda: create_access_token(user["id"], user["email"], user["role"])[:24] + "...")

print("\nAll three stages passed. If the running server still 500s on login,")
print("the server process is executing different code or a different")
print("environment than this script - restart uvicorn and check it picked up")
print("the working directory and .env this script just used.")
