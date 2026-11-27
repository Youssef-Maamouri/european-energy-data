
import json
import hashlib
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from energy_intelligence.common.exceptions import (
    SourceConnectionError,
    StorageError,
)
from energy_intelligence.ingestion.entsoe.bronze_ingestion import (
    EntsoeBronzeIngestion,
)


@pytest.fixture
def mock_client():
    """Provide a mocked ENTSO-E client."""
    client = MagicMock()
    client.get.return_value = b"<xml>test response</xml>"
    return client


@pytest.fixture
def mock_storage():
    """Provide a mocked object storage."""
    return MagicMock()


@pytest.fixture
def ingestion(mock_client, mock_storage):
    """Provide an ingestion service with mocked dependencies."""
    return EntsoeBronzeIngestion(
        client=mock_client,
        storage=mock_storage,
    )


@pytest.fixture
def extraction_dates():
    """Provide a one-day UTC extraction interval."""
    return {
        "start_date": datetime(2025, 1, 1, tzinfo=timezone.utc),
        "end_date": datetime(2025, 1, 2, tzinfo=timezone.utc),
    }


# ---------------------------------------------------------
# Request parameter tests
# ---------------------------------------------------------


def test_build_request_params(ingestion, extraction_dates):
    """Test that German actual load parameters are built correctly."""

    params = ingestion._build_request_params(
        dataset_name="actual_load",
        country_code="DE",
        **extraction_dates,
    )

    assert params == {
        "documentType": "A65",
        "processType": "A16",
        "businessType": "A04",
        "outBiddingZone_Domain": "10Y1001A1001A82H",
        "periodStart": "202501010000",
        "periodEnd": "202501020000",
    }


def test_build_request_params_unknown_dataset(
    ingestion,
    extraction_dates,
):
    """Test that an unknown dataset raises ValueError."""

    with pytest.raises(ValueError, match="Unknown ENTSO-E dataset"):
        ingestion._build_request_params(
            dataset_name="unknown_dataset",
            country_code="DE",
            **extraction_dates,
        )


def test_build_request_params_unknown_country(
    ingestion,
    extraction_dates,
):
    """Test that an unknown country raises ValueError."""

    with pytest.raises(ValueError, match="Unknown country code"):
        ingestion._build_request_params(
            dataset_name="actual_load",
            country_code="XX",
            **extraction_dates,
        )


# ---------------------------------------------------------
# Ingestion tests
# ---------------------------------------------------------


def test_ingest_success(
    ingestion,
    mock_client,
    mock_storage,
    extraction_dates,
):
    """Test successful extraction and upload of XML and metadata."""

    raw_data = b"<xml>test response</xml>"

    object_key = ingestion.ingest(
        dataset_name="actual_load",
        country_code="DE",
        **extraction_dates,
    )

    # Verify that the ENTSO-E client was called.
    mock_client.get.assert_called_once()

    # Two objects must be uploaded: XML and metadata.
    assert mock_storage.upload_bytes.call_count == 2

    xml_upload = mock_storage.upload_bytes.call_args_list[0].kwargs
    metadata_upload = mock_storage.upload_bytes.call_args_list[1].kwargs

    # Verify original XML upload.
    assert xml_upload["data"] == raw_data
    assert xml_upload["bucket_name"]
    assert xml_upload["object_key"] == object_key
    assert xml_upload["content_type"] == "application/xml"

    assert object_key.startswith(
        "source=entsoe/dataset=actual_load/"
        "country=DE/period=2025-01-01_to_2025-01-02/"
    )
    assert object_key.endswith("/data/data.xml")

    # Verify metadata object upload.
    expected_metadata_key = object_key.removesuffix(
        "/data/data.xml"
    ) + "/metadata/metadata.json"

    assert metadata_upload["object_key"] == expected_metadata_key
    assert metadata_upload["bucket_name"] == xml_upload["bucket_name"]
    assert metadata_upload["content_type"] == "application/json"

    metadata = json.loads(metadata_upload["data"].decode("utf-8"))

    assert metadata["source"] == "entsoe"
    assert metadata["dataset"] == "actual_load"
    assert metadata["country"] == "DE"
    assert metadata["period"] == "2025-01-01_to_2025-01-02"
    assert metadata["status"] == "SUCCESS"

    assert metadata["data"]["object_key"] == object_key
    assert metadata["data"]["file_name"] == "data.xml"
    assert metadata["data"]["file_size_bytes"] == len(raw_data)
    assert metadata["data"]["checksum_sha256"] == (
        hashlib.sha256(raw_data).hexdigest()
    )

    assert metadata["request"]["start_date"] == (
        "2025-01-01T00:00:00+00:00"
    )
    assert metadata["request"]["end_date"] == (
        "2025-01-02T00:00:00+00:00"
    )

    assert metadata["request"]["parameters"] == (
        mock_client.get.call_args.args[0]
    )

    assert metadata["extraction_id"] in object_key


def test_ingest_api_failure(
    ingestion,
    mock_client,
    mock_storage,
    extraction_dates,
):
    """Test that API exceptions propagate without uploading data."""

    mock_client.get.side_effect = SourceConnectionError(
        "Could not connect to ENTSO-E."
    )

    with pytest.raises(SourceConnectionError):
        ingestion.ingest(
            dataset_name="actual_load",
            country_code="DE",
            **extraction_dates,
        )

    mock_client.get.assert_called_once()
    mock_storage.upload_bytes.assert_not_called()


def test_ingest_xml_upload_failure(
    ingestion,
    mock_client,
    mock_storage,
    extraction_dates,
):
    """Test that XML upload failure prevents metadata upload."""

    mock_storage.upload_bytes.side_effect = StorageError(
        "Could not upload XML."
    )

    with pytest.raises(StorageError):
        ingestion.ingest(
            dataset_name="actual_load",
            country_code="DE",
            **extraction_dates,
        )

    mock_client.get.assert_called_once()

    # Only the XML upload was attempted.
    assert mock_storage.upload_bytes.call_count == 1

    xml_upload = mock_storage.upload_bytes.call_args.kwargs

    assert xml_upload["content_type"] == "application/xml"


def test_ingest_metadata_upload_failure(
    ingestion,
    mock_client,
    mock_storage,
    extraction_dates,
):
    """Test that metadata upload failure propagates after XML upload."""

    def upload_side_effect(**kwargs):
        if kwargs["content_type"] == "application/json":
            raise StorageError("Could not upload metadata.")

    mock_storage.upload_bytes.side_effect = upload_side_effect

    with pytest.raises(StorageError, match="Could not upload metadata"):
        ingestion.ingest(
            dataset_name="actual_load",
            country_code="DE",
            **extraction_dates,
        )

    mock_client.get.assert_called_once()

    # XML and metadata uploads were both attempted.
    assert mock_storage.upload_bytes.call_count == 2

    xml_upload = mock_storage.upload_bytes.call_args_list[0].kwargs
    metadata_upload = mock_storage.upload_bytes.call_args_list[1].kwargs

    assert xml_upload["content_type"] == "application/xml"
    assert metadata_upload["content_type"] == "application/json"


def test_ingest_invalid_date_range(ingestion, extraction_dates):
    """Test that an invalid extraction interval is rejected."""

    with pytest.raises(ValueError, match="End date must be later"):
        ingestion.ingest(
            dataset_name="actual_load",
            country_code="DE",
            start_date=extraction_dates["end_date"],
            end_date=extraction_dates["start_date"],
        )


def test_ingest_rejects_naive_datetimes(ingestion):
    """Test that timezone-naive dates are rejected."""

    with pytest.raises(ValueError, match="timezone-aware"):
        ingestion.ingest(
            dataset_name="actual_load",
            country_code="DE",
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 2, tzinfo=timezone.utc),
        )


def test_ingest_empty_response(
    ingestion,
    mock_client,
    mock_storage,
    extraction_dates,
):
    """Test that an empty API response is not uploaded."""

    mock_client.get.return_value = b""

    with pytest.raises(ValueError, match="empty response"):
        ingestion.ingest(
            dataset_name="actual_load",
            country_code="DE",
            **extraction_dates,
        )

    mock_storage.upload_bytes.assert_not_called()


# ---------------------------------------------------------
# Context manager tests
# ---------------------------------------------------------


def test_context_manager_closes_owned_client():
    """Test that the service closes a client it created itself."""

    with patch(
        "energy_intelligence.ingestion.entsoe.bronze_ingestion.EntsoeClient"
    ) as client_class:
        client = client_class.return_value

        with EntsoeBronzeIngestion():
            pass

        client.close.assert_called_once()


def test_context_manager_does_not_close_injected_client(
    ingestion,
    mock_client,
):
    """Test that an injected client remains owned by its caller."""

    with ingestion:
        pass

    mock_client.close.assert_not_called()


# ---------------------------------------------------------
# Period partition tests
# ---------------------------------------------------------


@pytest.mark.parametrize(
    "start_date, end_date, expected",
    [
        # Full year
        (
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2026, 1, 1, tzinfo=timezone.utc),
            "period=2025",
        ),

        # Full month
        (
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 2, 1, tzinfo=timezone.utc),
            "period=2025-01",
        ),

        # December: month boundary crosses into the next year
        (
            datetime(2025, 12, 1, tzinfo=timezone.utc),
            datetime(2026, 1, 1, tzinfo=timezone.utc),
            "period=2025-12",
        ),

        # Partial date range
        (
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 1, 2, tzinfo=timezone.utc),
            "period=2025-01-01_to_2025-01-02",
        ),

        # Partial-day extraction
        (
            datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc),
            datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc),
            "period=2025-01-01T0000Z_to_2025-01-01T1200Z",
        ),
    ],
)
def test_format_period_partition_returns_expected_partition(
    start_date,
    end_date,
    expected,
):
    """Test that extraction periods produce the expected partition."""

    result = EntsoeBronzeIngestion._format_period_partition(
        start_date,
        end_date,
    )

    assert result == expected


def test_format_period_partition_normalizes_timezones():
    """Test that equivalent timestamps produce the same UTC partition."""

    start_date = datetime(
        2025,
        1,
        1,
        1,
        0,
        tzinfo=timezone(timedelta(hours=1)),
    )

    end_date = datetime(
        2025,
        1,
        2,
        1,
        0,
        tzinfo=timezone(timedelta(hours=1)),
    )

    result = EntsoeBronzeIngestion._format_period_partition(
        start_date,
        end_date,
    )

    assert result == "period=2025-01-01_to_2025-01-02"


@pytest.mark.parametrize(
    "start_date, end_date",
    [
        (
            datetime(2025, 1, 1),
            datetime(2025, 1, 2, tzinfo=timezone.utc),
        ),
        (
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 1, 2),
        ),
    ],
)
def test_format_period_partition_rejects_naive_datetimes(
    start_date,
    end_date,
):
    """Test that timezone-naive extraction dates are rejected."""

    with pytest.raises(ValueError, match="timezone-aware"):
        EntsoeBronzeIngestion._format_period_partition(
            start_date,
            end_date,
        )


def test_format_period_partition_rejects_invalid_date_range():
    """Test that an end date earlier than the start date is rejected."""

    start_date = datetime(2025, 1, 2, tzinfo=timezone.utc)
    end_date = datetime(2025, 1, 1, tzinfo=timezone.utc)

    with pytest.raises(
        ValueError,
        match="End date must be later than start date",
    ):
        EntsoeBronzeIngestion._format_period_partition(
            start_date,
            end_date,
        )


def test_format_period_partition_rejects_equal_dates():
    """Test that an empty extraction interval is rejected."""

    date = datetime(2025, 1, 1, tzinfo=timezone.utc)

    with pytest.raises(
        ValueError,
        match="End date must be later than start date",
    ):
        EntsoeBronzeIngestion._format_period_partition(
            date,
            date,
        )
