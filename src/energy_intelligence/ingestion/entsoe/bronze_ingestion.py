
import logging
from datetime import datetime, timezone

from energy_intelligence.config.settings import settings
from energy_intelligence.config.yaml_loader import load_yaml
from energy_intelligence.ingestion.entsoe.client import EntsoeClient
from energy_intelligence.ingestion.entsoe.metadata import (
    build_extraction_metadata,
    build_metadata_object_key,
)
from energy_intelligence.storage.object_storage import ObjectStorage


logger = logging.getLogger(__name__)


class EntsoeBronzeIngestion:
    """
    Coordinates ENTSO-E data extraction and raw storage in Bronze.

    Each successful extraction produces two objects:
    - The original ENTSO-E XML response.
    - A JSON metadata document describing that response.
    """

    def __init__(
        self,
        client: EntsoeClient | None = None,
        storage: ObjectStorage | None = None,
    ) -> None:
        # Track ownership to know which dependencies this service can close.
        self._owns_client = client is None

        self.client = client if client is not None else EntsoeClient()
        self.storage = storage if storage is not None else ObjectStorage()

        self.countries_config = load_yaml("countries.yaml")
        self.datasets_config = load_yaml("entsoe_datasets.yaml")

    @staticmethod
    def _format_entsoe_date(date: datetime) -> str:
        """Convert a timezone-aware datetime into ENTSO-E UTC format."""

        if date.tzinfo is None or date.utcoffset() is None:
            raise ValueError("Extraction dates must be timezone-aware.")

        utc_date = date.astimezone(timezone.utc)
        return utc_date.strftime("%Y%m%d%H%M")

    def _build_request_params(
        self,
        dataset_name: str,
        country_code: str,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, str]:
        """Build API parameters for a single-country ENTSO-E dataset."""

        datasets = self.datasets_config["datasets"]
        countries = self.countries_config["countries"]

        if dataset_name not in datasets:
            raise ValueError(f"Unknown ENTSO-E dataset: {dataset_name}")

        if country_code not in countries:
            raise ValueError(f"Unknown country code: {country_code}")

        dataset = datasets[dataset_name]
        country = countries[country_code]

        area_parameter = dataset.get("area_parameter")

        if not area_parameter:
            raise NotImplementedError(
                f"Area handling for '{dataset_name}' "
                "has not been implemented yet."
            )

        params = {
            "documentType": dataset["document_type"],
            area_parameter: country["bidding_zone"],
            "periodStart": self._format_entsoe_date(start_date),
            "periodEnd": self._format_entsoe_date(end_date),
        }

        if "process_type" in dataset:
            params["processType"] = dataset["process_type"]

        if "business_type" in dataset:
            params["businessType"] = dataset["business_type"]

        return params

    def ingest(
        self,
        dataset_name: str,
        country_code: str,
        start_date: datetime,
        end_date: datetime,
    ) -> str:
        """
        Retrieve raw ENTSO-E data and store it in the Bronze bucket.

        The original XML is uploaded first, followed by its metadata.

        Returns:
            The MinIO object key of the stored XML response.

        Raises:
            ValueError: If the dates are invalid or the response is empty.
            API/storage exceptions: Propagated to the caller.
        """

        # Validate the interval before making an API request.
        if (
            start_date.tzinfo is None
            or start_date.utcoffset() is None
            or end_date.tzinfo is None
            or end_date.utcoffset() is None
        ):
            raise ValueError("Extraction dates must be timezone-aware.")

        if end_date <= start_date:
            raise ValueError("End date must be later than start date.")

        # Normalize dates to UTC for consistent partitioning and metadata.
        start_utc = start_date.astimezone(timezone.utc)
        end_utc = end_date.astimezone(timezone.utc)

        params = self._build_request_params(
            dataset_name=dataset_name,
            country_code=country_code,
            start_date=start_utc,
            end_date=end_utc,
        )

        logger.info(
            "Starting ENTSO-E Bronze ingestion: dataset=%s country=%s",
            dataset_name,
            country_code,
        )

        # Retrieve original response bytes.
        # No parsing or transformation is performed in Bronze.
        raw_data = self.client.get(params)

        if not raw_data:
            raise ValueError("ENTSO-E returned an empty response.")

        # Generate a unique identifier for this extraction attempt.
        extraction_time = datetime.now(timezone.utc)

        extraction_id = extraction_time.strftime(
            "%Y%m%dT%H%M%S%fZ"
        )

        # Generate the human-readable period partition.
        period_partition = self._format_period_partition(
            start_utc,
            end_utc,
        )

        # Remove the partition prefix for the metadata field.
        period = period_partition.removeprefix("period=")

        # Store the XML and metadata in separate sibling directories.
        extraction_prefix = (
            f"source=entsoe/"
            f"dataset={dataset_name}/"
            f"country={country_code}/"
            f"{period_partition}/"
            f"extraction_id={extraction_id}/"
        )

        data_object_key = f"{extraction_prefix}data/data.xml"

        metadata_object_key = build_metadata_object_key(
            data_object_key
        )

        # -----------------------------------------------------
        # Step 1: Upload original XML
        # -----------------------------------------------------

        self.storage.upload_bytes(
            data=raw_data,
            bucket_name=settings.bronze_bucket,
            object_key=data_object_key,
            content_type="application/xml",
        )

        logger.info(
            "Raw XML uploaded: bucket=%s object=%s",
            settings.bronze_bucket,
            data_object_key,
        )

        # -----------------------------------------------------
        # Step 2: Build extraction metadata
        # -----------------------------------------------------

        metadata_bytes = build_extraction_metadata(
            source="entsoe",
            dataset=dataset_name,
            country=country_code,
            period=period,
            extraction_id=extraction_id,
            object_key=data_object_key,
            raw_data=raw_data,
            start_date=start_utc,
            end_date=end_utc,
            request_parameters=params,
            downloaded_at=extraction_time,
        )

        # -----------------------------------------------------
        # Step 3: Upload extraction metadata
        # -----------------------------------------------------

        self.storage.upload_bytes(
            data=metadata_bytes,
            bucket_name=settings.bronze_bucket,
            object_key=metadata_object_key,
            content_type="application/json",
        )

        logger.info(
            "Extraction metadata uploaded: bucket=%s object=%s",
            settings.bronze_bucket,
            metadata_object_key,
        )

        logger.info(
            "Bronze ingestion completed: dataset=%s country=%s "
            "period=%s extraction_id=%s",
            dataset_name,
            country_code,
            period,
            extraction_id,
        )

        # Preserve the existing runner interface.
        # The runner receives the XML object key.
        return data_object_key

    @staticmethod
    def _format_period_partition(
        start_date: datetime,
        end_date: datetime,
    ) -> str:
        """
        Build a human-readable partition from the requested UTC period.

        Examples:
        - Full year: period=2025
        - Full month: period=2025-01
        - Partial date range: period=2025-01-01_to_2025-01-02

        The end date is exclusive, following ENTSO-E conventions.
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

        midnight = datetime.min.time()

        # Recognize requests covering an entire calendar year.
        if (
            start.month == 1
            and start.day == 1
            and start.time() == midnight
            and end == datetime(
                start.year + 1,
                1,
                1,
                tzinfo=timezone.utc,
            )
        ):
            return f"period={start.year}"

        # Recognize requests covering an entire calendar month.
        if start.day == 1 and start.time() == midnight:
            if start.month == 12:
                next_month = datetime(
                    start.year + 1,
                    1,
                    1,
                    tzinfo=timezone.utc,
                )
            else:
                next_month = datetime(
                    start.year,
                    start.month + 1,
                    1,
                    tzinfo=timezone.utc,
                )

            if end == next_month:
                return f"period={start:%Y-%m}"

        # Keep arbitrary partial periods distinguishable.
        if start.time() == midnight and end.time() == midnight:
            return (
                f"period={start:%Y-%m-%d}_to_"
                f"{end:%Y-%m-%d}"
            )

        # Preserve hours and minutes for partial-day extractions.
        return (
            f"period={start:%Y-%m-%dT%H%MZ}_to_"
            f"{end:%Y-%m-%dT%H%MZ}"
        )

    def close(self) -> None:
        """Close the HTTP client only if this service created it."""

        if self._owns_client:
            self.client.close()

    def __enter__(self):
        """Allow the ingestion service to be used as a context manager."""
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        """Release resources when leaving the context."""
        self.close()
