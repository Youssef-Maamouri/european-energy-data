
import logging
import math
import time

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from energy_intelligence.config.settings import settings
from energy_intelligence.ingestion.entsoe.bronze_ingestion import (
    EntsoeBronzeIngestion,
)
from energy_intelligence.ingestion.entsoe.manifest import (
    build_manifest_object_key,
    build_run_manifest,
    generate_run_id,
)
from energy_intelligence.storage.object_storage import ObjectStorage


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# Execution result models
# ---------------------------------------------------------


class ExtractionStatus(str, Enum):
    """Possible outcomes of an individual extraction."""

    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class IngestionRunStatus(str, Enum):
    """Possible outcomes of a complete ingestion run."""

    SUCCESS = "SUCCESS"
    PARTIAL_FAILURE = "PARTIAL_FAILURE"
    FAILED = "FAILED"


@dataclass
class ExtractionResult:
    """Represent the outcome of one ENTSO-E extraction."""

    country: str
    dataset: str
    period: str
    start_date: datetime
    end_date: datetime
    status: ExtractionStatus
    object_key: str | None = None
    error: str | None = None


@dataclass
class IngestionRunResult:
    """Represent the outcome of an entire ingestion execution."""

    dataset: str
    start_date: datetime
    end_date: datetime
    results: list[ExtractionResult] = field(default_factory=list)

    # Run-level metadata.
    run_id: str = ""
    started_at: datetime | None = None
    completed_at: datetime | None = None
    manifest_object_key: str | None = None

    @property
    def total(self) -> int:
        """Return the total number of extraction attempts."""
        return len(self.results)

    @property
    def successful(self) -> int:
        """Return the number of successful extractions."""
        return sum(
            result.status == ExtractionStatus.SUCCESS
            for result in self.results
        )

    @property
    def failed(self) -> int:
        """Return the number of failed extractions."""
        return sum(
            result.status == ExtractionStatus.FAILED
            for result in self.results
        )

    @property
    def status(self) -> IngestionRunStatus:
        """Determine the overall execution status."""
        if self.failed == 0:
            return IngestionRunStatus.SUCCESS

        if self.successful == 0:
            return IngestionRunStatus.FAILED

        return IngestionRunStatus.PARTIAL_FAILURE


# ---------------------------------------------------------
# ENTSO-E Bronze runner
# ---------------------------------------------------------


class EntsoeBronzeRunner:
    """
    Coordinate multiple ENTSO-E Bronze extraction requests.

    The runner receives both the ingestion service and object storage
    through dependency injection.

    It does not directly communicate with ENTSO-E.
    It coordinates extraction jobs and uploads their run manifest.
    """

    def __init__(
        self,
        ingestion_service: EntsoeBronzeIngestion,
        storage: ObjectStorage,
        request_delay_seconds: float = 0.0,
    ) -> None:
        """
        Initialize the runner with its dependencies.

        Args:
            ingestion_service: Service responsible for individual
                ENTSO-E API extractions and Bronze uploads.
            storage: Object storage used to upload the run manifest.
            request_delay_seconds: Waiting time between extraction requests.
                Defaults to zero for tests and flexible reuse.
        """

        if (
            isinstance(request_delay_seconds, bool)
            or not isinstance(request_delay_seconds, (int, float))
            or not math.isfinite(request_delay_seconds)
            or request_delay_seconds < 0
        ):
            raise ValueError(
                "request_delay_seconds must be a finite, non-negative number."
            )

        self.ingestion_service = ingestion_service
        self.storage = storage
        self.request_delay_seconds = float(request_delay_seconds)

    @staticmethod
    def generate_monthly_intervals(
        start_date: datetime,
        end_date: datetime,
    ) -> list[tuple[datetime, datetime]]:
        """
        Generate monthly extraction intervals.

        Both dates must be timezone-aware.
        The start is inclusive and the end is exclusive.
        """

        if (
            start_date.tzinfo is None
            or start_date.utcoffset() is None
            or end_date.tzinfo is None
            or end_date.utcoffset() is None
        ):
            raise ValueError("Extraction dates must be timezone-aware.")

        start = start_date.astimezone(timezone.utc)
        end = end_date.astimezone(timezone.utc)

        if end <= start:
            raise ValueError("End date must be later than start date.")

        intervals = []
        current_start = start

        while current_start < end:
            if current_start.month == 12:
                next_month = datetime(
                    current_start.year + 1,
                    1,
                    1,
                    tzinfo=timezone.utc,
                )
            else:
                next_month = datetime(
                    current_start.year,
                    current_start.month + 1,
                    1,
                    tzinfo=timezone.utc,
                )

            current_end = min(next_month, end)

            intervals.append((current_start, current_end))
            current_start = current_end

        return intervals

    def run(
        self,
        dataset_name: str,
        countries: list[str],
        start_date: datetime,
        end_date: datetime,
    ) -> IngestionRunResult:
        """
        Execute monthly Bronze extractions for multiple countries.

        A failure in one extraction is recorded without stopping
        the remaining extraction jobs.

        Between extraction attempts, the runner optionally waits for
        request_delay_seconds to control the request frequency.

        After all extraction attempts, upload a run-level manifest.

        Args:
            dataset_name: ENTSO-E dataset to extract.
            countries: Country codes to process.
            start_date: Inclusive beginning of the extraction range.
            end_date: Exclusive end of the extraction range.

        Returns:
            An IngestionRunResult containing every extraction outcome
            and the uploaded manifest location.
        """

        # -----------------------------------------------------
        # 1. Validate the requested run.
        # -----------------------------------------------------

        if not dataset_name or not dataset_name.strip():
            raise ValueError("Dataset name cannot be empty.")

        if not countries:
            raise ValueError("At least one country must be provided.")

        if any(not country or not country.strip() for country in countries):
            raise ValueError("Country codes cannot be empty.")

        if len(countries) != len(set(countries)):
            raise ValueError("Country codes must not contain duplicates.")

        intervals = self.generate_monthly_intervals(
            start_date=start_date,
            end_date=end_date,
        )

        # -----------------------------------------------------
        # 2. Initialize run-level information.
        # -----------------------------------------------------

        started_at = datetime.now(timezone.utc)
        run_id = generate_run_id(started_at)

        run_result = IngestionRunResult(
            dataset=dataset_name,
            start_date=start_date.astimezone(timezone.utc),
            end_date=end_date.astimezone(timezone.utc),
            run_id=run_id,
            started_at=started_at,
        )

        total_extractions = len(countries) * len(intervals)
        completed_extractions = 0

        logger.info(
            "Starting ENTSO-E Bronze run: run_id=%s, dataset=%s, "
            "countries=%s, periods=%s, total=%s, delay=%.2fs",
            run_id,
            dataset_name,
            len(countries),
            len(intervals),
            total_extractions,
            self.request_delay_seconds,
        )

        # -----------------------------------------------------
        # 3. Execute individual extractions.
        # -----------------------------------------------------

        for country in countries:
            for period_start, period_end in intervals:
                period = period_start.strftime("%Y-%m")

                logger.info(
                    "Starting extraction: run_id=%s, country=%s, "
                    "dataset=%s, period=%s",
                    run_id,
                    country,
                    dataset_name,
                    period,
                )

                try:
                    object_key = self.ingestion_service.ingest(
                        dataset_name=dataset_name,
                        country_code=country,
                        start_date=period_start,
                        end_date=period_end,
                    )

                    extraction_result = ExtractionResult(
                        country=country,
                        dataset=dataset_name,
                        period=period,
                        start_date=period_start,
                        end_date=period_end,
                        status=ExtractionStatus.SUCCESS,
                        object_key=object_key,
                    )

                    logger.info(
                        "Extraction succeeded: run_id=%s, country=%s, "
                        "period=%s, object_key=%s",
                        run_id,
                        country,
                        period,
                        object_key,
                    )

                except Exception as exc:
                    error_message = f"{type(exc).__name__}: {exc}"

                    extraction_result = ExtractionResult(
                        country=country,
                        dataset=dataset_name,
                        period=period,
                        start_date=period_start,
                        end_date=period_end,
                        status=ExtractionStatus.FAILED,
                        error=error_message,
                    )

                    logger.exception(
                        "Extraction failed: run_id=%s, country=%s, "
                        "dataset=%s, period=%s",
                        run_id,
                        country,
                        dataset_name,
                        period,
                    )

                run_result.results.append(extraction_result)

                # Track completed extraction attempts.
                completed_extractions += 1

                logger.info(
                    "Extraction progress: %s/%s",
                    completed_extractions,
                    total_extractions,
                )

                # Wait before the next extraction, but not after
                # the final extraction.
                if (
                    completed_extractions < total_extractions
                    and self.request_delay_seconds > 0
                ):
                    logger.debug(
                        "Waiting %.2f seconds before next extraction.",
                        self.request_delay_seconds,
                    )
                    time.sleep(self.request_delay_seconds)

        # -----------------------------------------------------
        # 4. Finalize the run.
        # -----------------------------------------------------

        completed_at = datetime.now(timezone.utc)
        run_result.completed_at = completed_at

        logger.info(
            "ENTSO-E Bronze extractions completed: run_id=%s, "
            "status=%s, total=%s, successful=%s, failed=%s",
            run_id,
            run_result.status.value,
            run_result.total,
            run_result.successful,
            run_result.failed,
        )

        # -----------------------------------------------------
        # 5. Build and upload the run manifest.
        # -----------------------------------------------------

        manifest_bytes = build_run_manifest(
            run_result=run_result,
            run_id=run_id,
            started_at=started_at,
            completed_at=completed_at,
        )

        manifest_object_key = build_manifest_object_key(run_id)

        logger.info(
            "Uploading ingestion run manifest: run_id=%s, "
            "object_key=%s",
            run_id,
            manifest_object_key,
        )

        try:
            self.storage.upload_bytes(
                data=manifest_bytes,
                bucket_name=settings.bronze_bucket,
                object_key=manifest_object_key,
                content_type="application/json",
            )
        except Exception:
            logger.exception(
                "Failed to upload ingestion run manifest: run_id=%s",
                run_id,
            )
            raise

        run_result.manifest_object_key = manifest_object_key

        logger.info(
            "Ingestion run manifest uploaded successfully: "
            "run_id=%s, object_key=%s",
            run_id,
            manifest_object_key,
        )

        return run_result
