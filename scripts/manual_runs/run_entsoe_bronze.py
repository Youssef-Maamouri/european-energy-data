
import logging
import time
from datetime import datetime, timezone

from energy_intelligence.common.logging_config import setup_logging
from energy_intelligence.config.settings import settings
from energy_intelligence.ingestion.entsoe.bronze_ingestion import (
    EntsoeBronzeIngestion,
)
from energy_intelligence.ingestion.entsoe.runner import (
    EntsoeBronzeRunner,
)
from energy_intelligence.storage.object_storage import ObjectStorage
from energy_intelligence.storage.storage_initializer import StorageInitializer


# ---------------------------------------------------------
# Study configuration
# ---------------------------------------------------------

DATASET_NAME = "actual_load"

COUNTRIES = ["DE", "FR", "ES", "NL"]

START_DATE = datetime(2025, 1, 1, tzinfo=timezone.utc)
END_DATE = datetime(2026, 1, 1, tzinfo=timezone.utc)

REQUEST_DELAY_SECONDS = 1.0


def main() -> int:
    """Run the full-year ENTSO-E actual-load Bronze ingestion."""

    setup_logging()
    logger = logging.getLogger(__name__)

    execution_start = time.perf_counter()

    # -----------------------------------------------------
    # 1. Pre-flight checks
    # -----------------------------------------------------

    if not settings.entsoe_api_token:
        logger.error(
            "ENTSO-E API token is missing. Check your .env configuration."
        )
        return 1

    if not COUNTRIES or len(COUNTRIES) != len(set(COUNTRIES)):
        logger.error("Invalid or duplicate country configuration.")
        return 1

    if END_DATE <= START_DATE:
        logger.error("End date must be later than start date.")
        return 1

    # -----------------------------------------------------
    # 2. Calculate expected workload
    # -----------------------------------------------------

    intervals = EntsoeBronzeRunner.generate_monthly_intervals(
        START_DATE,
        END_DATE,
    )

    expected_extractions = len(COUNTRIES) * len(intervals)

    logger.info("========== ENTSO-E BRONZE INGESTION ==========")
    logger.info("Dataset: %s", DATASET_NAME)
    logger.info("Countries: %s", COUNTRIES)
    logger.info("Start date: %s", START_DATE.isoformat())
    logger.info("End date (exclusive): %s", END_DATE.isoformat())
    logger.info("Monthly intervals per country: %s", len(intervals))
    logger.info("Expected extractions: %s", expected_extractions)
    logger.info("Request delay: %.2f seconds", REQUEST_DELAY_SECONDS)

    # -----------------------------------------------------
    # 3. Initialize storage
    # -----------------------------------------------------

    try:
        storage = ObjectStorage()

        initializer = StorageInitializer(object_storage=storage)
        initializer.initialize_buckets()

        logger.info("Object storage initialized successfully.")

    except Exception:
        logger.exception("Failed to initialize object storage.")
        return 1

    # -----------------------------------------------------
    # 4. Execute ingestion
    # -----------------------------------------------------

    try:
        with EntsoeBronzeIngestion(storage=storage) as ingestion:
            runner = EntsoeBronzeRunner(
                ingestion_service=ingestion,
                storage=storage,
                request_delay_seconds=REQUEST_DELAY_SECONDS,
            )

            result = runner.run(
                dataset_name=DATASET_NAME,
                countries=COUNTRIES,
                start_date=START_DATE,
                end_date=END_DATE,
            )

    except Exception:
        logger.exception("ENTSO-E Bronze ingestion execution failed.")
        return 1

    # -----------------------------------------------------
    # 5. Execution summary
    # -----------------------------------------------------

    execution_duration = time.perf_counter() - execution_start

    logger.info("========== INGESTION SUMMARY ==========")
    logger.info("Run ID: %s", result.run_id)
    logger.info("Status: %s", result.status.value)
    logger.info("Total extractions: %s", result.total)
    logger.info("Successful: %s", result.successful)
    logger.info("Failed: %s", result.failed)
    logger.info("Manifest: %s", result.manifest_object_key)
    logger.info("Duration: %.2f seconds", execution_duration)

    if result.failed:
        logger.error("Some extractions failed:")

        for extraction in result.results:
            if extraction.error:
                logger.error(
                    "%s | %s | %s",
                    extraction.country,
                    extraction.period,
                    extraction.error,
                )

        return 1

    if result.total != expected_extractions:
        logger.error(
            "Extraction count mismatch: expected=%s, actual=%s",
            expected_extractions,
            result.total,
        )
        return 1

    logger.info(
        "All %s monthly extractions completed successfully.",
        result.total,
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
