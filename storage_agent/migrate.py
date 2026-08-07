"""
Move compressed archive files to a cheaper (cold/infrequent-access)
storage tier, if one is actually configured.

No object storage bucket exists anywhere in this project today (see
config.py's module docstring, point 2) — STORAGE_S3_BUCKET is unset by
default, and move_to_cold_storage() checks for it before importing boto3
or attempting anything, reporting "not configured" rather than pretending
to move data somewhere that doesn't exist. boto3 itself is an optional
import (only needed if a bucket IS configured) so this module doesn't
hard-fail in environments that never intend to use S3.
"""
import logging
import os
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class MigrationResult:
    source_path: str
    success: bool
    detail: str
    dry_run: bool = False
    configured: bool = True


def move_to_cold_storage(
    local_path: str,
    bucket: Optional[str],
    prefix: str,
    storage_class: str,
    dry_run: bool = True,
) -> MigrationResult:
    if not bucket:
        return MigrationResult(
            source_path=local_path, success=True, configured=False,
            detail="STORAGE_S3_BUCKET is not set — no cold storage tier configured, archive stays local",
        )

    key = prefix.rstrip("/") + "/" + os.path.basename(local_path)

    if dry_run:
        logger.info("[dry_run] would upload %s to s3://%s/%s (storage class %s) and delete local copy",
                     local_path, bucket, key, storage_class)
        return MigrationResult(
            source_path=local_path, success=True, dry_run=True,
            detail=f"dry_run: would upload to s3://{bucket}/{key} (storage class {storage_class})",
        )

    try:
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError:
        return MigrationResult(
            source_path=local_path, success=False,
            detail="boto3 is not installed in this environment — cannot upload to S3",
        )

    try:
        client = boto3.client("s3")
        client.upload_file(local_path, bucket, key, ExtraArgs={"StorageClass": storage_class})
    except (BotoCoreError, ClientError, OSError) as e:
        logger.exception("move_to_cold_storage: upload failed for %s", local_path)
        return MigrationResult(source_path=local_path, success=False, detail=f"upload failed: {e}")

    try:
        os.remove(local_path)
    except OSError as e:
        # Upload succeeded but local cleanup failed — not fatal, just noisy;
        # the next cleanup_old_archives() pass will catch it eventually.
        logger.warning("move_to_cold_storage: uploaded but failed to remove local copy %s: %s", local_path, e)
        return MigrationResult(
            source_path=local_path, success=True,
            detail=f"uploaded to s3://{bucket}/{key}, but local copy could not be removed: {e}",
        )

    return MigrationResult(source_path=local_path, success=True, detail=f"moved to s3://{bucket}/{key}")
