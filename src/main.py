"""
main.py – Orchestrator for the WhatsApp Energy Price bot.

Execution modes
---------------
1. **Direct** (default): Run the pipeline once immediately.
   ``python main.py``

2. **Scheduled**: Keep running and trigger at a configured time each day.
   ``python main.py --schedule``
   The time is read from ``SCHEDULE_TIME`` (default ``18:00``).

3. **Dry-run**: Run the pipeline but do NOT send the WhatsApp message.
   ``python main.py --dry-run``
   Useful for testing the HA connection and message formatting.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Resolve .env – look in the project root (one level above src/)
# ---------------------------------------------------------------------------
_SRC_DIR = Path(__file__).parent
_ROOT_DIR = _SRC_DIR.parent
load_dotenv(_ROOT_DIR / ".env", override=False)

# ---------------------------------------------------------------------------
# Logging setup – do this AFTER dotenv so LOG_LEVEL can come from .env
# ---------------------------------------------------------------------------
_LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, _LOG_LEVEL, logging.INFO),
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Local imports (after path is set up)
# ---------------------------------------------------------------------------
sys.path.insert(0, str(_SRC_DIR))

from analyzer import PriceAnalyzer  # noqa: E402
from ha_client import HomeAssistantClient, HomeAssistantError  # noqa: E402
from message_builder import MessageBuilder  # noqa: E402
from whatsapp_sender import create_sender  # noqa: E402


# ---------------------------------------------------------------------------
# Core pipeline
# ---------------------------------------------------------------------------


def run_pipeline(dry_run: bool = False) -> None:
    """Execute the full fetch → analyse → build → send pipeline."""

    # -- Read configuration --------------------------------------------------
    ha_url = os.getenv("HOME_ASSISTANT_URL")
    ha_token = os.getenv("HOME_ASSISTANT_TOKEN")
    sensor_id = os.getenv("SENSOR_ID", "sensor.energy_prices")
    recipient = os.getenv("WHATSAPP_GROUP_ID", "")
    use_ai = os.getenv("USE_AI", "false").lower() == "true"
    top_n = int(os.getenv("TOP_N_HOURS", "3"))

    if not ha_url:
        logger.error("HOME_ASSISTANT_URL is not set. Aborting.")
        sys.exit(1)
    if not ha_token:
        logger.error("HOME_ASSISTANT_TOKEN is not set. Aborting.")
        sys.exit(1)
    if not recipient and not dry_run:
        logger.warning(
            "WHATSAPP_GROUP_ID is not set. Message will be logged but not sent."
        )

    logger.info("Starting energy price pipeline (sensor=%s, dry_run=%s)", sensor_id, dry_run)

    # -- Step 1: Fetch from Home Assistant -----------------------------------
    try:
        with HomeAssistantClient(ha_url, ha_token) as client:
            raw_prices = client.get_tomorrow_prices(sensor_id)
    except HomeAssistantError as exc:
        logger.error("Failed to fetch prices from Home Assistant: %s", exc)
        sys.exit(1)

    if not raw_prices:
        logger.error("No price data returned for tomorrow. Aborting.")
        sys.exit(1)

    logger.info("Fetched %d hourly price entries.", len(raw_prices))

    # -- Step 2: Analyse -----------------------------------------------------
    analyzer = PriceAnalyzer(top_n=top_n)
    analysis = analyzer.analyse(raw_prices)

    # -- Step 3: Build message -----------------------------------------------
    builder = MessageBuilder(use_ai=use_ai)
    message = builder.build(analysis)

    logger.info("Generated message:\n%s", message)

    if dry_run:
        logger.info("Dry-run mode: skipping WhatsApp send.")
        print("\n" + "=" * 60)
        print(message)
        print("=" * 60 + "\n")
        return

    # -- Step 4: Send via WhatsApp -------------------------------------------
    if not recipient:
        logger.warning("No recipient configured – logging message only.")
        print(message)
        return

    try:
        sender = create_sender()
        sender.send(recipient, message)
        logger.info("Pipeline completed successfully.")
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to send WhatsApp message: %s", exc, exc_info=True)
        sys.exit(1)


# ---------------------------------------------------------------------------
# Scheduler wrapper
# ---------------------------------------------------------------------------


def run_scheduled(schedule_time: str) -> None:
    """Block and trigger :func:`run_pipeline` daily at *schedule_time*."""
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler  # noqa: PLC0415
        from apscheduler.triggers.cron import CronTrigger  # noqa: PLC0415
    except ImportError as exc:
        logger.error(
            "APScheduler is not installed. Run: pip install apscheduler"
        )
        raise SystemExit(1) from exc

    hour, minute = schedule_time.split(":")
    scheduler = BlockingScheduler(timezone="Europe/Amsterdam")
    scheduler.add_job(
        run_pipeline,
        trigger=CronTrigger(hour=int(hour), minute=int(minute)),
        id="energy_price_job",
        replace_existing=True,
    )
    logger.info(
        "Scheduler started – pipeline will run daily at %s (Europe/Amsterdam).",
        schedule_time,
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


# ---------------------------------------------------------------------------
# CLI entry-point
# ---------------------------------------------------------------------------


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="WhatsApp Energy Price Message bot"
    )
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="Run as a long-lived scheduler instead of executing once.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and analyse data but do NOT send the WhatsApp message.",
    )
    parser.add_argument(
        "--time",
        default=os.getenv("SCHEDULE_TIME", "18:00"),
        metavar="HH:MM",
        help="Time to send the message daily (used with --schedule). "
             "Default: %(default)s",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    if args.schedule:
        # In scheduled mode honour --dry-run by monkey-patching the callable
        if args.dry_run:
            import functools  # noqa: PLC0415

            global run_pipeline  # noqa: PLW0603
            run_pipeline = functools.partial(run_pipeline, dry_run=True)
        run_scheduled(args.time)
    else:
        run_pipeline(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
