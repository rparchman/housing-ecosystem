"""
Scheduler Service
-----------------
Runs:
    - Weekly GIS Revalidation Agent
    - Weekly Fusion Pipeline (scrape land banks -> join to GIS parcels ->
      normalize -> aggregate into pipeline/config/statewide_landbank_dataset.json)
    - Monthly GIS Discovery Agent
    - Daily offer deadline / inspection / document expiration reminders
    - Monthly statewide report

This container stays alive indefinitely and executes jobs on schedule.
"""

import os

from apscheduler.schedulers.blocking import BlockingScheduler
from datetime import datetime
from dotenv import load_dotenv

from pipeline.agents.gis_revalidation_agent import GISRevalidationAgent
from pipeline.agents.gis_discovery_agent import GISDiscoveryAgent
from pipeline.agents.fusion_pipeline_agent import FusionPipelineAgent
from pipeline.utils.alert_service import AlertService
import reminder_jobs

load_dotenv()

# Configure alerts from environment (injected via the Helm "secrets" template
# in production). Previously these were hardcoded placeholder strings, so
# alerts silently went nowhere even though real secrets were available in the
# pod's environment.
alert = AlertService(
    slack_webhook=os.getenv("SLACK_WEBHOOK"),
    email_sender=os.getenv("EMAIL_SENDER"),
    email_password=os.getenv("EMAIL_PASSWORD"),
    email_recipient=os.getenv("EMAIL_RECIPIENT"),
)


def weekly_revalidation():
    print("\n=== Weekly GIS Revalidation ===")
    print(f"Started @ {datetime.now()}")

    agent = GISRevalidationAgent(
        slack_webhook=alert.slack_webhook,
        email_sender=alert.email_sender,
        email_password=alert.email_password,
        email_recipient=alert.email_recipient
    )

    validated = agent.run()

    if len(validated) == 0:
        alert.notify(
            "Weekly GIS Revalidation Failure",
            "All counties failed revalidation. Statewide ingestion may be broken."
        )

    print(f"Completed @ {datetime.now()}\n")


def weekly_fusion_pipeline():
    """
    Runs the actual data pipeline that produces
    pipeline/config/statewide_landbank_dataset.json:
        scrape land bank inventories -> join to GIS parcels (using
        counties_validated.json from the revalidation job above) -> normalize
        -> aggregate statewide.

    This was previously never scheduled at all — GISRevalidationAgent and
    GISDiscoveryAgent only validate GIS endpoint connectivity, they don't
    scrape or produce parcel records, which is why the statewide dataset was
    always empty/placeholder in production.
    """
    print("\n=== Weekly Fusion Pipeline ===")
    print(f"Started @ {datetime.now()}")

    try:
        result = FusionPipelineAgent().run()
        # StatewideAggregationAgent.run() (the last step) returns a flat list
        # of parcel records.
        print(f"Fusion pipeline produced {len(result)} records.")
    except Exception as e:
        print(f"Fusion pipeline failed: {e}")
        alert.notify(
            "Weekly Fusion Pipeline Failure",
            f"The fusion pipeline (scrape -> join -> normalize -> aggregate) failed: {e}",
        )
        raise

    print(f"Completed @ {datetime.now()}\n")


def monthly_discovery():
    print("\n=== Monthly GIS Discovery ===")
    print(f"Started @ {datetime.now()}")

    discovery = GISDiscoveryAgent()
    discovered = discovery.run()

    print(f"Discovered {len(discovered)} counties.")

    # Revalidate newly discovered endpoints
    revalidator = GISRevalidationAgent(
        slack_webhook=alert.slack_webhook,
        email_sender=alert.email_sender,
        email_password=alert.email_password,
        email_recipient=alert.email_recipient
    )

    validated = revalidator.run()

    alert.notify(
        "Monthly GIS Discovery Completed",
        f"Discovered {len(discovered)} counties. Validated {len(validated)}."
    )

    print(f"Completed @ {datetime.now()}\n")


def daily_offer_deadline_reminders():
    print("\n=== Daily Offer Deadline Reminders ===")
    print(f"Started @ {datetime.now()}")
    count = reminder_jobs.offer_deadline_reminders(alert, days_ahead=3)
    print(f"{count} offer(s) with deadline in the next 3 days.")
    print(f"Completed @ {datetime.now()}\n")


def daily_inspection_reminders():
    print("\n=== Daily Inspection Reminders ===")
    print(f"Started @ {datetime.now()}")
    count = reminder_jobs.inspection_reminders(alert, days_ahead=1)
    print(f"{count} inspection(s) scheduled in the next day.")
    print(f"Completed @ {datetime.now()}\n")


def daily_document_expiration_alerts():
    print("\n=== Daily Document Expiration Alerts ===")
    print(f"Started @ {datetime.now()}")
    count = reminder_jobs.document_expiration_alerts(alert, days_ahead=7)
    print(f"{count} document(s) expiring in the next 7 days.")
    print(f"Completed @ {datetime.now()}\n")


def monthly_land_bank_report():
    print("\n=== Monthly Land Bank Report ===")
    print(f"Started @ {datetime.now()}")
    summary = reminder_jobs.monthly_report(alert)
    print(f"Report summary: {summary}")
    print(f"Completed @ {datetime.now()}\n")


def main():
    scheduler = BlockingScheduler()

    # Weekly revalidation — Sunday @ 3 AM
    scheduler.add_job(
        weekly_revalidation,
        trigger="cron",
        day_of_week="sun",
        hour=3,
        minute=0,
        id="weekly_revalidation"
    )

    # Weekly fusion pipeline — Sunday @ 3:30 AM, after revalidation has had
    # time to refresh counties_validated.json that the join step depends on.
    scheduler.add_job(
        weekly_fusion_pipeline,
        trigger="cron",
        day_of_week="sun",
        hour=3,
        minute=30,
        id="weekly_fusion_pipeline"
    )

    # Monthly discovery — 1st of month @ 4 AM
    scheduler.add_job(
        monthly_discovery,
        trigger="cron",
        day=1,
        hour=4,
        minute=0,
        id="monthly_discovery"
    )

    # Daily offer deadline reminders — every day @ 7 AM
    scheduler.add_job(
        daily_offer_deadline_reminders,
        trigger="cron",
        hour=7,
        minute=0,
        id="daily_offer_deadline_reminders"
    )

    # Daily inspection reminders — every day @ 7:15 AM
    scheduler.add_job(
        daily_inspection_reminders,
        trigger="cron",
        hour=7,
        minute=15,
        id="daily_inspection_reminders"
    )

    # Daily document expiration alerts — every day @ 7:30 AM
    scheduler.add_job(
        daily_document_expiration_alerts,
        trigger="cron",
        hour=7,
        minute=30,
        id="daily_document_expiration_alerts"
    )

    # Monthly statewide report — 1st of month @ 6 AM
    scheduler.add_job(
        monthly_land_bank_report,
        trigger="cron",
        day=1,
        hour=6,
        minute=0,
        id="monthly_land_bank_report"
    )

    print("Scheduler Service Running...")
    print("Weekly @ Sunday 3:00 AM  (GIS revalidation)")
    print("Weekly @ Sunday 3:30 AM  (fusion pipeline)")
    print("Monthly @ 1st of month 4 AM (GIS discovery)")
    print("Daily @ 7:00 AM   (offer deadline reminders)")
    print("Daily @ 7:15 AM   (inspection reminders)")
    print("Daily @ 7:30 AM   (document expiration alerts)")
    print("Monthly @ 1st of month 6 AM (statewide report)\n")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("Scheduler stopped.")


if __name__ == "__main__":
    main()
