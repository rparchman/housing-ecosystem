"""
Logging helper for ingestion jobs. Previously called logging.basicConfig()
at import time with filename="logs/ingestion.log" — this raised
FileNotFoundError on import in any environment without a pre-existing
./logs directory (the repo doesn't ship one, and no other module in the app
does file-based logging config). Uses the standard module-logger pattern
instead, consistent with scheduler/reminder_jobs.py and the rest of the app;
handler/output configuration is left to whatever runs the process.
"""
import logging

logger = logging.getLogger(__name__)


def log_ingestion(county: str, count: int) -> None:
    logger.info("Ingested %d parcels for %s", count, county)
