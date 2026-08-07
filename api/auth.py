"""
Auth foundation: password hashing, JWT issuance/verification, and FastAPI
dependencies for authentication + role-based access control.

Everything else in the "full production" build (workflows, admin portal,
audit logging) depends on this existing first.
"""
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
import bcrypt
from jose import JWTError, jwt
from pydantic import BaseModel

from api.db import get_cursor

# --- Config -----------------------------------------------------------

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 12  # 12 hours

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)

# Work factor. 12 is the current common default; raising it costs login
# latency on every request and invalidates nothing (existing hashes carry
# their own cost parameter and keep verifying).
BCRYPT_ROUNDS = 12

# bcrypt hashes at most the first 72 BYTES of a password and ignores the
# rest. Silently truncating means "correct-horse-battery-staple..." and a
# 73rd-byte-different variant are the same password, so we reject instead:
# a caller who sends 100 bytes and is told nothing would reasonably believe
# all 100 protect the account. Note bytes, not characters - non-ASCII
# passwords hit this sooner than their length suggests.
MAX_PASSWORD_BYTES = 72


def _require_secret() -> str:
    """
    Read at call time, not import time. A module-level os.environ.get() binds
    whatever the environment happened to be when this module was first
    imported, which makes correctness depend on import ordering elsewhere -
    and it fails silently, surfacing as a 500 from login rather than an error
    that names the real problem.
    """
    secret = os.environ.get("JWT_SECRET")
    if not secret:
        raise RuntimeError(
            "JWT_SECRET is not set. Copy .env.example to .env and set a real "
            "value before starting the API - auth cannot function without it."
        )
    return secret


# Placeholders that ship in .env.example. Fine locally, never in a deployment:
# a shared, publicly-known secret means anyone can forge an admin token, which
# is indistinguishable from having no authentication at all.
PLACEHOLDER_SECRETS = {"change-me", "changeme", "secret", "please-change"}


def check_auth_config() -> None:
    """Called at startup so misconfiguration is a crash, not a 500 later."""
    secret = _require_secret()  # raises if unset

    if secret in PLACEHOLDER_SECRETS:
        message = (
            f"JWT_SECRET is still the placeholder {secret!r}. Anyone who knows "
            "it can forge an admin token for this deployment."
        )
        environment = os.environ.get("ENVIRONMENT", "development").lower()
        if environment in ("production", "prod", "staging"):
            raise RuntimeError(message + " Refusing to start.")
        logging.getLogger(__name__).warning("%s Acceptable locally only.", message)


# --- Password hashing ---------------------------------------------------

def hash_password(password: str) -> str:
    """
    bcrypt, called directly rather than through passlib.

    passlib 1.7.4 (last release 2020, effectively unmaintained) cannot
    initialise its bcrypt backend against bcrypt >= 4: its startup self-check
    probes for an old wraparound bug by hashing a deliberately over-long
    secret, and modern bcrypt raises ValueError on >72 bytes instead of
    truncating. The backend then fails to load, so EVERY verify() raises -
    which is what broke login here.

    The stored format is unchanged ($2b$ bcrypt), so existing hashes keep
    verifying and nobody needs a password reset.
    """
    encoded = password.encode("utf-8")
    if len(encoded) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_BYTES} bytes")
    return bcrypt.hashpw(encoded, bcrypt.gensalt(BCRYPT_ROUNDS)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """
    False for a bad password, never an exception.

    A raised exception here becomes a 500, and a 500 on login is a much worse
    signal than a 401: it tells an attacker they hit something unusual, and
    it hides real outages behind what looks like a bug. Malformed or
    truncated hashes in the database are exactly the case that should fail
    closed and quietly.
    """
    encoded = password.encode("utf-8")
    if len(encoded) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(encoded, password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        logging.getLogger(__name__).warning(
            "Unverifiable password hash encountered", exc_info=True
        )
        return False


# --- JWT ------------------------------------------------------------

class TokenPayload(BaseModel):
    sub: str        # user id, as a string (JWT spec convention)
    role: str
    email: str


def create_access_token(user_id: int, email: str, role: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(user_id), "email": email, "role": role, "exp": expire}
    return jwt.encode(payload, _require_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> TokenPayload:
    try:
        payload = jwt.decode(token, _require_secret(), algorithms=[JWT_ALGORITHM])
        return TokenPayload(sub=payload["sub"], role=payload["role"], email=payload["email"])
    except (JWTError, KeyError) as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e


# --- User lookup ---------------------------------------------------------

def get_user_by_email(email: str) -> Optional[dict]:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.email, u.password_hash, u.full_name, u.is_active,
                   r.name AS role
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE u.email = %(email)s
            """,
            {"email": email},
        )
        return cur.fetchone()


def get_user_by_id(user_id: int) -> Optional[dict]:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.email, u.full_name, u.is_active, r.name AS role
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE u.id = %(id)s
            """,
            {"id": user_id},
        )
        return cur.fetchone()


def user_has_county_access(user_id: int, role: str, county: str) -> bool:
    """
    True if this user may act on data scoped to `county` on the County
    Dashboard. 'admin' always has every county. Everyone else needs an
    explicit grant in user_county_access (see
    db/migrations/0006_user_county_access.sql and
    PUT /auth/users/{id}/counties).
    """
    if role == "admin":
        return True
    with get_cursor() as cur:
        cur.execute(
            "SELECT 1 FROM user_county_access WHERE user_id = %(user_id)s AND lower(county) = lower(%(county)s)",
            {"user_id": user_id, "county": county},
        )
        return cur.fetchone() is not None


def user_granted_counties(user_id: int) -> list[str]:
    """
    Every county explicitly granted to this user.

    Callers must handle 'admin' themselves — an admin has access to every
    county without needing a row here, so an empty list from this function
    means "no explicit grants," not "no access." Used to scope list
    endpoints to a user's own counties when they haven't named one.
    """
    with get_cursor() as cur:
        cur.execute(
            "SELECT county FROM user_county_access WHERE user_id = %(user_id)s ORDER BY county",
            {"user_id": user_id},
        )
        return [row["county"] for row in cur.fetchall()]


# --- FastAPI dependencies ---------------------------------------------

async def get_current_user(token: Optional[str] = Depends(oauth2_scheme)) -> dict:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(token)
    user = get_user_by_id(int(payload.sub))
    if user is None or not user["is_active"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


async def get_current_user_optional(token: Optional[str] = Depends(oauth2_scheme)) -> Optional[dict]:
    """
    For endpoints that behave differently for logged-in vs anonymous users
    (e.g. the public offer-submission endpoint) without requiring auth.
    """
    if not token:
        return None
    try:
        payload = decode_access_token(token)
    except HTTPException:
        return None
    return get_user_by_id(int(payload.sub))


def require_role(*allowed_roles: str):
    """
    FastAPI dependency factory: require_role("staff", "director", "admin").
    Usage: `current_user: dict = Depends(require_role("admin"))`
    """
    async def _check(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user['role']}' is not permitted to perform this action",
            )
        return current_user
    return _check
