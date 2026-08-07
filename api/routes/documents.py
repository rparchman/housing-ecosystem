"""
Document upload, listing, download and deletion.

Storage is local disk for now (DOCUMENT_STORAGE_DIR, default
<repo>/data/documents). The `documents` table already separates `filename`
(what the user called it) from `storage_path` (where it actually lives), so
moving to S3/MinIO later is a change to this module and a backfill of
storage_path, not a schema migration.

Two things to know about the local-disk choice:

1. It is NOT durable across pod restarts unless the directory is a mounted
   volume. On Kubernetes that means a PVC; the Helm chart doesn't define one
   yet, so a restart loses uploads. Fine for a pilot on one host, not fine
   for production - track it before real documents go in.
2. There is no encryption at rest beyond whatever the filesystem provides.
   Deeds and title reports are exactly the sort of thing a FOIA or records
   policy will have something to say about.
"""
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from api.access import assert_parcel_county_access, scope_filter_to_granted_counties
from api.auth import require_role
from api.db import get_cursor
from api import audit

router = APIRouter()

VALID_TYPES = {"deed", "title_report", "inspection_report", "survey", "photo", "other"}

# 25 MB. Scanned deeds and surveys are routinely several MB; anything an
# order of magnitude past that is a mistake or an attack, and the API pod
# has no business buffering it.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024

# Executables and scripts are refused outright. These files get served back
# to browsers, and a land bank portal is not a place to host arbitrary
# active content.
BLOCKED_EXTENSIONS = {
    ".exe", ".dll", ".bat", ".cmd", ".com", ".scr", ".msi", ".ps1", ".sh",
    ".js", ".jar", ".vbs", ".php", ".py", ".html", ".htm", ".svg",
}


def storage_root() -> Path:
    root = Path(os.environ.get("DOCUMENT_STORAGE_DIR") or Path(__file__).resolve().parents[2] / "data" / "documents")
    root.mkdir(parents=True, exist_ok=True)
    return root


def _resolve_parent(cur, parcel_id, offer_id, acquisition_id, current_user) -> str:
    """
    Validates the single-parent rule and authorizes against the parcel the
    document ultimately hangs off, resolving through offer/acquisition when
    it isn't attached to a parcel directly.

    The DB has a CHECK enforcing exactly one parent, but relying on the
    constraint alone produces an opaque 500 instead of a usable 400.
    """
    provided = [p for p in (parcel_id, offer_id, acquisition_id) if p is not None]
    if len(provided) != 1:
        raise HTTPException(
            400, "Provide exactly one of parcel_id, offer_id or acquisition_id."
        )

    if parcel_id is not None:
        assert_parcel_county_access(cur, parcel_id, current_user)
        return parcel_id

    if offer_id is not None:
        cur.execute("SELECT parcel_id FROM offers WHERE id = %(id)s", {"id": offer_id})
        row = cur.fetchone()
        if row is None:
            raise HTTPException(404, "Offer not found")
    else:
        cur.execute("SELECT parcel_id FROM acquisitions WHERE id = %(id)s", {"id": acquisition_id})
        row = cur.fetchone()
        if row is None:
            raise HTTPException(404, "Acquisition not found")

    assert_parcel_county_access(cur, row["parcel_id"], current_user)
    return row["parcel_id"]


@router.post("", status_code=201)
@router.post("/")
async def upload_document(
    file: UploadFile = File(...),
    type: str = Form(...),
    parcel_id: Optional[str] = Form(None),
    offer_id: Optional[int] = Form(None),
    acquisition_id: Optional[int] = Form(None),
    expires_at: Optional[datetime] = Form(None),
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    if type not in VALID_TYPES:
        raise HTTPException(400, f"type must be one of {sorted(VALID_TYPES)}")

    original_name = Path(file.filename or "upload").name  # strips any directory component
    extension = Path(original_name).suffix.lower()
    if extension in BLOCKED_EXTENSIONS:
        raise HTTPException(400, f"Files of type '{extension}' are not accepted.")

    contents = await file.read()
    if len(contents) == 0:
        raise HTTPException(400, "Uploaded file is empty.")
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")

    # The stored name is a UUID, never anything the client supplied. That
    # removes path traversal ("../../etc/passwd"), collisions between two
    # people uploading "deed.pdf", and filesystem-specific naming problems in
    # one stroke. The human-readable name is preserved in the DB column.
    stored_name = f"{uuid.uuid4().hex}{extension}"
    destination = storage_root() / stored_name

    with get_cursor(commit=True) as cur:
        _resolve_parent(cur, parcel_id, offer_id, acquisition_id, current_user)

        # Write the file only after authorization passes, so a rejected
        # request never leaves an orphan on disk.
        destination.write_bytes(contents)

        try:
            cur.execute(
                """
                INSERT INTO documents (
                    parcel_id, offer_id, acquisition_id, type, filename,
                    storage_path, uploaded_by, expires_at
                )
                VALUES (
                    %(parcel_id)s, %(offer_id)s, %(acquisition_id)s, %(type)s, %(filename)s,
                    %(storage_path)s, %(uploaded_by)s, %(expires_at)s
                )
                RETURNING id, parcel_id, offer_id, acquisition_id, type, filename,
                          uploaded_by, uploaded_at, expires_at
                """,
                {
                    "parcel_id": parcel_id,
                    "offer_id": offer_id,
                    "acquisition_id": acquisition_id,
                    "type": type,
                    "filename": original_name,
                    "storage_path": str(destination),
                    "uploaded_by": current_user["id"],
                    "expires_at": expires_at,
                },
            )
            created = cur.fetchone()
        except Exception:
            # Don't leave the file behind if the row didn't land.
            destination.unlink(missing_ok=True)
            raise

    audit.record(
        "create", "document", str(created["id"]),
        actor_user_id=current_user["id"], after=dict(created),
    )
    return created


@router.get("")
@router.get("/")
def list_documents(
    parcel_id: Optional[str] = Query(None),
    offer_id: Optional[int] = Query(None),
    acquisition_id: Optional[int] = Query(None),
    expiring_days: Optional[int] = Query(None, ge=1, le=365, description="Only documents expiring within N days"),
    county: Optional[str] = Query(None),
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    with get_cursor() as cur:
        where = []
        params: dict = {}

        # LEFT JOIN through both paths so a document attached to an offer or
        # acquisition is still county-scoped correctly.
        scope_sql, scope_params = scope_filter_to_granted_counties(cur, current_user, county)
        if scope_sql:
            where.append(scope_sql)
            params.update(scope_params or {})

        if parcel_id:
            where.append("d.parcel_id = %(parcel_id)s")
            params["parcel_id"] = parcel_id
        if offer_id:
            where.append("d.offer_id = %(offer_id)s")
            params["offer_id"] = offer_id
        if acquisition_id:
            where.append("d.acquisition_id = %(acquisition_id)s")
            params["acquisition_id"] = acquisition_id
        if expiring_days:
            where.append("d.expires_at BETWEEN now() AND now() + make_interval(days => %(days)s)")
            params["days"] = expiring_days

        where_clause = f"WHERE {' AND '.join(where)}" if where else ""
        cur.execute(
            f"""
            SELECT d.id, d.parcel_id, d.offer_id, d.acquisition_id, d.type,
                   d.filename, d.uploaded_by, d.uploaded_at, d.expires_at,
                   p.county, p.address
            FROM documents d
            LEFT JOIN offers o ON o.id = d.offer_id
            LEFT JOIN acquisitions a ON a.id = d.acquisition_id
            LEFT JOIN parcels p
                   ON p.id = COALESCE(d.parcel_id, o.parcel_id, a.parcel_id)
            {where_clause}
            ORDER BY d.uploaded_at DESC
            LIMIT 500
            """,
            params,
        )
        results = cur.fetchall()

    return {"count": len(results), "results": results}


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT d.id, d.filename, d.storage_path,
                   COALESCE(d.parcel_id, o.parcel_id, a.parcel_id) AS resolved_parcel_id
            FROM documents d
            LEFT JOIN offers o ON o.id = d.offer_id
            LEFT JOIN acquisitions a ON a.id = d.acquisition_id
            WHERE d.id = %(id)s
            """,
            {"id": document_id},
        )
        doc = cur.fetchone()
        if doc is None:
            raise HTTPException(404, "Document not found")

        assert_parcel_county_access(cur, doc["resolved_parcel_id"], current_user)

    path = Path(doc["storage_path"])
    # Confine to the storage root even though storage_path is written by this
    # service: if a bad row ever gets in, this refuses to serve /etc/shadow.
    try:
        path.resolve().relative_to(storage_root().resolve())
    except ValueError:
        raise HTTPException(500, "Document is stored outside the configured storage directory.")

    if not path.exists():
        # Local disk is not durable across pod restarts without a volume, so
        # say what's actually wrong instead of a bare 404.
        raise HTTPException(
            410, "The stored file is missing. It may have been lost in a restart if "
                 "DOCUMENT_STORAGE_DIR is not on a persistent volume."
        )

    return FileResponse(path, filename=doc["filename"])


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: int,
    current_user: dict = Depends(require_role("director", "admin")),
):
    """
    Director/admin only. Deleting a document is a records action with
    retention implications, so it sits a rung above the staff who upload.
    """
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            SELECT d.id, d.filename, d.storage_path, d.type,
                   COALESCE(d.parcel_id, o.parcel_id, a.parcel_id) AS resolved_parcel_id
            FROM documents d
            LEFT JOIN offers o ON o.id = d.offer_id
            LEFT JOIN acquisitions a ON a.id = d.acquisition_id
            WHERE d.id = %(id)s
            """,
            {"id": document_id},
        )
        doc = cur.fetchone()
        if doc is None:
            raise HTTPException(404, "Document not found")

        assert_parcel_county_access(cur, doc["resolved_parcel_id"], current_user)
        cur.execute("DELETE FROM documents WHERE id = %(id)s", {"id": document_id})

    # Remove the row first, then the bytes. A file left on disk after a
    # successful delete is recoverable clutter; a row pointing at a file
    # that's already gone is a broken download for every future reader.
    Path(doc["storage_path"]).unlink(missing_ok=True)

    audit.record(
        "delete", "document", str(document_id),
        actor_user_id=current_user["id"], before=dict(doc),
    )
    return None
