from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field

from api.auth import (
    create_access_token,
    get_current_user,
    get_user_by_email,
    hash_password,
    require_role,
    verify_password,
)
from api.db import get_cursor
from api import audit
from api.michigan_counties import MICHIGAN_COUNTIES
from api.rate_limit import rate_limit

VALID_ROLES = ("public", "staff", "director", "admin")

router = APIRouter()


class RegisterRequest(BaseModel):
    email: EmailStr
    # Bounded at both ends. The upper bound is bcrypt's 72-BYTE limit (see
    # api.auth.MAX_PASSWORD_BYTES): rejecting here turns what would be a 500
    # from hash_password into a 422 that tells the applicant what's wrong.
    # max_length counts characters, so a non-ASCII password can still exceed
    # 72 bytes inside this limit - hash_password stays the real guard.
    password: str = Field(min_length=8, max_length=72)
    full_name: str | None = None


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str | None
    role: str
    # Explicit county-rights grants (user_county_access) — which specific
    # counties this account is allowed to manage on the County Dashboard.
    # Meaningless/ignored for 'admin' accounts, which implicitly have
    # rights to every county regardless of what (if anything) is granted
    # here.
    counties: list[str] = []


def _get_user_counties(cur, user_id: int) -> list[str]:
    cur.execute(
        "SELECT county FROM user_county_access WHERE user_id = %(user_id)s ORDER BY county",
        {"user_id": user_id},
    )
    return [row["county"] for row in cur.fetchall()]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    # 5 accounts/hour/IP — generous for a real applicant, tight enough to
    # blunt scripted mass account creation.
    dependencies=[Depends(rate_limit("register", limit=5, window_seconds=3600))],
)
def register(body: RegisterRequest):
    """
    Public self-registration. Always assigns the 'public' role — staff,
    director, and admin roles are assigned by an existing admin via
    PUT /auth/users/{id}/role (not implemented here yet; see docs/architecture.md).
    """
    if get_user_by_email(body.email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")

    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO users (email, password_hash, full_name, role_id)
            SELECT %(email)s, %(password_hash)s, %(full_name)s, id FROM roles WHERE name = 'public'
            RETURNING id, email, full_name
            """,
            {
                "email": body.email,
                "password_hash": hash_password(body.password),
                "full_name": body.full_name,
            },
        )
        row = cur.fetchone()

    audit.record("create", "user", str(row["id"]), after={"email": body.email, "role": "public"})

    return UserOut(id=row["id"], email=row["email"], full_name=row["full_name"], role="public")


@router.post(
    "/login",
    response_model=TokenResponse,
    # 5 attempts/min/IP — enough for a real user who fat-fingers a password
    # once or twice, tight enough that brute-forcing/credential-stuffing a
    # password stops being free. See api/rate_limit.py for the per-worker
    # caveat under gunicorn's 4 workers.
    dependencies=[Depends(rate_limit("login", limit=5, window_seconds=60))],
)
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    """
    OAuth2 password flow. `username` field is the user's email (OAuth2's
    spec names it "username" regardless of what the identifier actually is).
    """
    user = get_user_by_email(form_data.username)
    if user is None or not verify_password(form_data.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user["is_active"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is disabled")

    token = create_access_token(user_id=user["id"], email=user["email"], role=user["role"])
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserOut)
def me(current_user: dict = Depends(get_current_user)):
    with get_cursor() as cur:
        counties = _get_user_counties(cur, current_user["id"])
    return UserOut(
        id=current_user["id"],
        email=current_user["email"],
        full_name=current_user["full_name"],
        role=current_user["role"],
        counties=counties,
    )


class UpdateRoleRequest(BaseModel):
    role: str


@router.get("/users", response_model=list[UserOut])
def list_users(current_user: dict = Depends(require_role("admin"))):
    """
    Admin-only. Lists every account so an admin can find the user id to
    promote via PUT /auth/users/{id}/role — self-registration (see
    register() above) always assigns 'public', so this is the only path
    to a staff/director/admin account.
    """
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.email, u.full_name, r.name AS role
            FROM users u
            JOIN roles r ON r.id = u.role_id
            ORDER BY u.id
            """
        )
        rows = cur.fetchall()

        # One extra query for every user's county grants, rather than N+1
        # (one per row) — grouped in Python since it's a small table.
        cur.execute("SELECT user_id, county FROM user_county_access ORDER BY county")
        counties_by_user: dict[int, list[str]] = {}
        for grant in cur.fetchall():
            counties_by_user.setdefault(grant["user_id"], []).append(grant["county"])

    return [
        UserOut(**row, counties=counties_by_user.get(row["id"], []))
        for row in rows
    ]


@router.put("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    body: UpdateRoleRequest,
    current_user: dict = Depends(require_role("admin")),
):
    """
    Admin-only. Changes a user's role. Bootstrapping the very first admin
    account can't go through this endpoint (nobody would be able to call
    it yet) — use db/promote_user.py once, directly against the database,
    to create that first admin.
    """
    if body.role not in VALID_ROLES:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown role '{body.role}'. Must be one of: {', '.join(VALID_ROLES)}",
        )

    with get_cursor(commit=True) as cur:
        cur.execute("SELECT id, name FROM roles WHERE name = %(role)s", {"role": body.role})
        role_row = cur.fetchone()
        if role_row is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown role '{body.role}'")

        cur.execute(
            """
            UPDATE users SET role_id = %(role_id)s WHERE id = %(user_id)s
            RETURNING id, email, full_name
            """,
            {"role_id": role_row["id"], "user_id": user_id},
        )
        row = cur.fetchone()
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
        counties = _get_user_counties(cur, user_id)

    audit.record(
        "update_role",
        "user",
        str(user_id),
        actor_user_id=current_user["id"],
        after={"role": body.role},
    )
    return UserOut(id=row["id"], email=row["email"], full_name=row["full_name"], role=body.role, counties=counties)


class UpdateCountiesRequest(BaseModel):
    counties: list[str]


@router.put("/users/{user_id}/counties", response_model=UserOut)
def update_user_counties(
    user_id: int,
    body: UpdateCountiesRequest,
    current_user: dict = Depends(require_role("admin")),
):
    """
    Admin-only. Sets the full list of counties this user has rights to
    manage on the County Dashboard — replace-all semantics (whatever's
    passed here becomes the complete grant list, not an incremental add).
    Meaningless for 'admin' accounts, which see every county regardless;
    this is really for staff/director accounts.
    """
    unknown = sorted(set(body.counties) - set(MICHIGAN_COUNTIES))
    if unknown:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown county name(s): {', '.join(unknown)}",
        )

    with get_cursor(commit=True) as cur:
        cur.execute("SELECT id, email, full_name FROM users WHERE id = %(id)s", {"id": user_id})
        user_row = cur.fetchone()
        if user_row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

        cur.execute("DELETE FROM user_county_access WHERE user_id = %(user_id)s", {"user_id": user_id})
        # De-duplicate while preserving no particular order — the grant
        # list is presented sorted on every read anyway (_get_user_counties
        # orders by county).
        for county in sorted(set(body.counties)):
            cur.execute(
                """
                INSERT INTO user_county_access (user_id, county, granted_by)
                VALUES (%(user_id)s, %(county)s, %(granted_by)s)
                """,
                {"user_id": user_id, "county": county, "granted_by": current_user["id"]},
            )

        cur.execute(
            """
            SELECT u.id, u.email, u.full_name, r.name AS role
            FROM users u JOIN roles r ON r.id = u.role_id
            WHERE u.id = %(id)s
            """,
            {"id": user_id},
        )
        full_row = cur.fetchone()
        counties = _get_user_counties(cur, user_id)

    audit.record(
        "update_counties",
        "user",
        str(user_id),
        actor_user_id=current_user["id"],
        after={"counties": counties},
    )
    return UserOut(**full_row, counties=counties)
