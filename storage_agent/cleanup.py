"""
Cleanup actions for the Storage Optimization Agent: evict the in-process
tile cache, and delete local archive files past their retention window.

"Delete old tiles" (from the agent spec) is implemented as
`cleanup_tile_cache()`, which reuses
`county_agent.tiles.invalidate_cache()` rather than reimplementing it —
that in-memory dict is the only tile "storage" that exists anywhere in
this repo (see config.py's module docstring, point 1). There is no
on-disk or object-storage tile cache to walk and delete files from.
"""
import logging
import os
import time
from dataclasses import dataclass

from county_agent import tiles as county_tiles

logger = logging.getLogger(__name__)


@dataclass
class CleanupResult:
    action: str
    detail: str
    success: bool
    dry_run: bool = False
    items_affected: int = 0


def cleanup_tile_cache() -> CleanupResult:
    before = len(county_tiles._tile_cache)  # noqa: SLF001 — same-repo module, not a public API boundary issue
    county_tiles.invalidate_cache()
    logger.info("cleanup_tile_cache: cleared %d cached tile(s)", before)
    return CleanupResult(
        action="cleanup_tile_cache",
        detail=f"cleared {before} in-process cached tile(s) (county_agent.tiles has no on-disk/object storage to clean)",
        success=True,
        items_affected=before,
    )


def cleanup_old_archives(archive_dir: str, retention_days: int, dry_run: bool = True) -> CleanupResult:
    if not os.path.isdir(archive_dir):
        return CleanupResult(
            action="cleanup_old_archives", detail=f"{archive_dir} does not exist yet — nothing to clean",
            success=True, dry_run=dry_run,
        )

    cutoff = time.time() - (retention_days * 86400)
    candidates = []
    for name in os.listdir(archive_dir):
        path = os.path.join(archive_dir, name)
        if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
            candidates.append(path)

    if dry_run:
        logger.info("[dry_run] would delete %d archive file(s) older than %d days", len(candidates), retention_days)
        return CleanupResult(
            action="cleanup_old_archives",
            detail=f"dry_run: would delete {len(candidates)} file(s): {candidates}",
            success=True, dry_run=True, items_affected=len(candidates),
        )

    deleted = 0
    for path in candidates:
        try:
            os.remove(path)
            deleted += 1
        except OSError as e:
            logger.warning("cleanup_old_archives: failed to delete %s: %s", path, e)

    logger.info("cleanup_old_archives: deleted %d/%d file(s)", deleted, len(candidates))
    return CleanupResult(
        action="cleanup_old_archives",
        detail=f"deleted {deleted}/{len(candidates)} archive file(s) older than {retention_days} days",
        success=deleted == len(candidates), items_affected=deleted,
    )
