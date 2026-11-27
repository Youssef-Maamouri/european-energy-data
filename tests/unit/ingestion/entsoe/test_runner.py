
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock,patch

import pytest

from energy_intelligence.ingestion.entsoe.runner import (
    EntsoeBronzeRunner,
    ExtractionStatus,
    IngestionRunStatus,
)


# ---------------------------------------------------------
# Fixtures
# ---------------------------------------------------------


@pytest.fixture
def mock_ingestion_service():
    return MagicMock()


@pytest.fixture
def mock_storage():
    return MagicMock()


@pytest.fixture
def runner(mock_ingestion_service, mock_storage):
    return EntsoeBronzeRunner(
        ingestion_service=mock_ingestion_service,
        storage=mock_storage,
    )


@pytest.fixture
def one_month_range():
    return (
        datetime(2025, 1, 1, tzinfo=timezone.utc),
        datetime(2025, 2, 1, tzinfo=timezone.utc),
    )


# ---------------------------------------------------------
# Monthly interval generation tests
# ---------------------------------------------------------


def test_generate_monthly_intervals_full_year_2025(runner):
    """Test that a full year generates exactly 12 monthly intervals."""

    intervals = runner.generate_monthly_intervals(
        start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )

    assert len(intervals) == 12

    # Verify that consecutive intervals have no gaps or overlaps.
    for index in range(len(intervals) - 1):
        assert intervals[index][1] == intervals[index + 1][0]

    assert intervals[0] == (
        datetime(2025, 1, 1, tzinfo=timezone.utc),
        datetime(2025, 2, 1, tzinfo=timezone.utc),
    )

    assert intervals[-1] == (
        datetime(2025, 12, 1, tzinfo=timezone.utc),
        datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_generate_monthly_intervals_february_2025(runner):
    """Test that February 2025 ends on March 1."""

    intervals = runner.generate_monthly_intervals(
        start_date=datetime(2025, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2025, 3, 1, tzinfo=timezone.utc),
    )

    assert len(intervals) == 1

    start, end = intervals[0]

    assert start == datetime(2025, 2, 1, tzinfo=timezone.utc)
    assert end == datetime(2025, 3, 1, tzinfo=timezone.utc)
    assert (end - start).days == 28


def test_generate_monthly_intervals_february_2024(runner):
    """Test that leap-year February contains 29 days."""

    intervals = runner.generate_monthly_intervals(
        start_date=datetime(2024, 2, 1, tzinfo=timezone.utc),
        end_date=datetime(2024, 3, 1, tzinfo=timezone.utc),
    )

    assert len(intervals) == 1

    start, end = intervals[0]

    assert start == datetime(2024, 2, 1, tzinfo=timezone.utc)
    assert end == datetime(2024, 3, 1, tzinfo=timezone.utc)
    assert (end - start).days == 29


def test_generate_monthly_intervals_december(runner):
    """Test that December correctly transitions into the next year."""

    intervals = runner.generate_monthly_intervals(
        start_date=datetime(2025, 12, 1, tzinfo=timezone.utc),
        end_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )

    assert intervals == [
        (
            datetime(2025, 12, 1, tzinfo=timezone.utc),
            datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
    ]


def test_generate_monthly_intervals_partial_date_range(runner):
    """Test that partial months preserve the requested boundaries."""

    intervals = runner.generate_monthly_intervals(
        start_date=datetime(2025, 1, 15, tzinfo=timezone.utc),
        end_date=datetime(2025, 3, 10, tzinfo=timezone.utc),
    )

    assert intervals == [
        (
            datetime(2025, 1, 15, tzinfo=timezone.utc),
            datetime(2025, 2, 1, tzinfo=timezone.utc),
        ),
        (
            datetime(2025, 2, 1, tzinfo=timezone.utc),
            datetime(2025, 3, 1, tzinfo=timezone.utc),
        ),
        (
            datetime(2025, 3, 1, tzinfo=timezone.utc),
            datetime(2025, 3, 10, tzinfo=timezone.utc),
        ),
    ]


def test_generate_monthly_intervals_normalizes_timezones(runner):
    """Test that timezone-aware inputs are normalized to UTC."""

    utc_plus_one = timezone(timedelta(hours=1))

    intervals = runner.generate_monthly_intervals(
        start_date=datetime(2025, 1, 1, 1, 0, tzinfo=utc_plus_one),
        end_date=datetime(2025, 2, 1, 1, 0, tzinfo=utc_plus_one),
    )

    assert intervals == [
        (
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 2, 1, tzinfo=timezone.utc),
        )
    ]


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [
        (
            datetime(2025, 1, 1),
            datetime(2025, 2, 1, tzinfo=timezone.utc),
        ),
        (
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 2, 1),
        ),
    ],
)
def test_generate_monthly_intervals_rejects_naive_datetimes(
    runner,
    start_date,
    end_date,
):
    """Test that naive datetimes are rejected."""

    with pytest.raises(
        ValueError,
        match="timezone-aware",
    ):
        runner.generate_monthly_intervals(
            start_date=start_date,
            end_date=end_date,
        )


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [
        (
            datetime(2025, 2, 1, tzinfo=timezone.utc),
            datetime(2025, 1, 1, tzinfo=timezone.utc),
        ),
        (
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 1, 1, tzinfo=timezone.utc),
        ),
    ],
)
def test_generate_monthly_intervals_rejects_invalid_date_range(
    runner,
    start_date,
    end_date,
):
    """Test that end dates must be later than start dates."""

    with pytest.raises(
        ValueError,
        match="End date must be later than start date",
    ):
        runner.generate_monthly_intervals(
            start_date=start_date,
            end_date=end_date,
        )


# ---------------------------------------------------------
# Runner input validation tests
# ---------------------------------------------------------


def test_run_rejects_empty_dataset(runner, one_month_range):
    start_date, end_date = one_month_range

    with pytest.raises(ValueError, match="Dataset name cannot be empty"):
        runner.run(
            dataset_name=" ",
            countries=["DE"],
            start_date=start_date,
            end_date=end_date,
        )


def test_run_rejects_empty_countries(runner, one_month_range):
    start_date, end_date = one_month_range

    with pytest.raises(ValueError, match="At least one country"):
        runner.run(
            dataset_name="actual_load",
            countries=[],
            start_date=start_date,
            end_date=end_date,
        )


def test_run_rejects_empty_country_code(runner, one_month_range):
    start_date, end_date = one_month_range

    with pytest.raises(ValueError, match="Country codes cannot be empty"):
        runner.run(
            dataset_name="actual_load",
            countries=["DE", " "],
            start_date=start_date,
            end_date=end_date,
        )


# ---------------------------------------------------------
# Successful ingestion run tests
# ---------------------------------------------------------


def test_run_success_uploads_manifest(
    runner,
    mock_ingestion_service,
    mock_storage,
    one_month_range,
):
    """Test successful extraction and run manifest upload."""

    start_date, end_date = one_month_range

    mock_ingestion_service.ingest.return_value = (
        "source=entsoe/dataset=actual_load/"
        "country=DE/period=2025-01/"
        "extraction_id=test/data/data.xml"
    )

    result = runner.run(
        dataset_name="actual_load",
        countries=["DE"],
        start_date=start_date,
        end_date=end_date,
    )

    assert result.status == IngestionRunStatus.SUCCESS
    assert result.total == 1
    assert result.successful == 1
    assert result.failed == 0

    assert result.run_id
    assert result.started_at is not None
    assert result.completed_at is not None
    assert result.completed_at >= result.started_at

    assert result.manifest_object_key == (
        f"_metadata/ingestion_runs/"
        f"run_id={result.run_id}/manifest.json"
    )

    mock_ingestion_service.ingest.assert_called_once()

    mock_storage.upload_bytes.assert_called_once()

    upload_kwargs = mock_storage.upload_bytes.call_args.kwargs

    assert upload_kwargs["bucket_name"] is not None
    assert upload_kwargs["object_key"] == result.manifest_object_key
    assert upload_kwargs["content_type"] == "application/json"

    manifest = json.loads(upload_kwargs["data"].decode("utf-8"))

    assert manifest["run_id"] == result.run_id
    assert manifest["status"] == "SUCCESS"
    assert manifest["summary"] == {
        "total": 1,
        "successful": 1,
        "failed": 0,
    }


def test_run_processes_multiple_countries_and_months(
    runner,
    mock_ingestion_service,
    mock_storage,
):
    """Test that every country/month combination is extracted."""

    mock_ingestion_service.ingest.return_value = "test/data.xml"

    result = runner.run(
        dataset_name="actual_load",
        countries=["DE", "FR"],
        start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2025, 3, 1, tzinfo=timezone.utc),
    )

    assert result.total == 4
    assert result.successful == 4
    assert result.failed == 0

    assert mock_ingestion_service.ingest.call_count == 4
    assert mock_storage.upload_bytes.call_count == 1

    assert [
        (extraction.country, extraction.period)
        for extraction in result.results
    ] == [
        ("DE", "2025-01"),
        ("DE", "2025-02"),
        ("FR", "2025-01"),
        ("FR", "2025-02"),
    ]


# ---------------------------------------------------------
# Partial and complete extraction failure tests
# ---------------------------------------------------------


def test_run_records_partial_failure_and_uploads_manifest(
    runner,
    mock_ingestion_service,
    mock_storage,
    one_month_range,
):
    """Test that failed extractions are recorded without stopping the run."""

    start_date, end_date = one_month_range

    mock_ingestion_service.ingest.side_effect = [
        "test/de-data.xml",
        RuntimeError("ENTSO-E unavailable"),
    ]

    result = runner.run(
        dataset_name="actual_load",
        countries=["DE", "FR"],
        start_date=start_date,
        end_date=end_date,
    )

    assert result.status == IngestionRunStatus.PARTIAL_FAILURE
    assert result.total == 2
    assert result.successful == 1
    assert result.failed == 1

    assert mock_ingestion_service.ingest.call_count == 2

    # The manifest must still be uploaded.
    mock_storage.upload_bytes.assert_called_once()

    manifest = json.loads(
        mock_storage.upload_bytes.call_args.kwargs["data"].decode("utf-8")
    )

    assert manifest["status"] == "PARTIAL_FAILURE"
    assert manifest["summary"] == {
        "total": 2,
        "successful": 1,
        "failed": 1,
    }

    failed_extraction = manifest["extractions"][1]

    assert failed_extraction["country"] == "FR"
    assert failed_extraction["status"] == "FAILED"
    assert failed_extraction["object_key"] is None
    assert failed_extraction["error"] == (
        "RuntimeError: ENTSO-E unavailable"
    )


def test_run_all_extractions_fail_but_manifest_is_uploaded(
    runner,
    mock_ingestion_service,
    mock_storage,
    one_month_range,
):
    """Test that a fully failed run still produces a manifest."""

    start_date, end_date = one_month_range

    mock_ingestion_service.ingest.side_effect = RuntimeError(
        "ENTSO-E unavailable"
    )

    result = runner.run(
        dataset_name="actual_load",
        countries=["DE", "FR"],
        start_date=start_date,
        end_date=end_date,
    )

    assert result.status == IngestionRunStatus.FAILED
    assert result.total == 2
    assert result.successful == 0
    assert result.failed == 2

    assert mock_ingestion_service.ingest.call_count == 2
    mock_storage.upload_bytes.assert_called_once()

    manifest = json.loads(
        mock_storage.upload_bytes.call_args.kwargs["data"].decode("utf-8")
    )

    assert manifest["status"] == "FAILED"
    assert manifest["summary"] == {
        "total": 2,
        "successful": 0,
        "failed": 2,
    }

    assert all(
        extraction["status"] == "FAILED"
        for extraction in manifest["extractions"]
    )


# ---------------------------------------------------------
# Manifest upload failure tests
# ---------------------------------------------------------


def test_run_raises_when_manifest_upload_fails(
    runner,
    mock_ingestion_service,
    mock_storage,
    one_month_range,
):
    """Test that manifest storage failure is not silently ignored."""

    start_date, end_date = one_month_range

    mock_ingestion_service.ingest.return_value = "test/data.xml"

    mock_storage.upload_bytes.side_effect = RuntimeError(
        "MinIO unavailable"
    )

    with pytest.raises(RuntimeError, match="MinIO unavailable"):
        runner.run(
            dataset_name="actual_load",
            countries=["DE"],
            start_date=start_date,
            end_date=end_date,
        )

    mock_ingestion_service.ingest.assert_called_once()
    mock_storage.upload_bytes.assert_called_once()





def test_runner_applies_request_delay_between_extractions(
    mock_ingestion_service,
    mock_storage,
):
    mock_ingestion_service.ingest.return_value = (
        "source=entsoe/dataset=actual_load/country=DE/"
        "period=2025-01/extraction_id=test/data/data.xml"
    )

    runner = EntsoeBronzeRunner(
        ingestion_service=mock_ingestion_service,
        storage=mock_storage,
        request_delay_seconds=1.0,
    )

    start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end_date = datetime(2025, 3, 1, tzinfo=timezone.utc)

    with patch(
        "energy_intelligence.ingestion.entsoe.runner.time.sleep"
    ) as sleep:
        runner.run(
            dataset_name="actual_load",
            countries=["DE"],
            start_date=start_date,
            end_date=end_date,
        )

    # January and February produce two extraction attempts.
    # Therefore, there should be exactly one delay.
    sleep.assert_called_once_with(1.0)


def test_runner_does_not_sleep_after_last_extraction(
    mock_ingestion_service,
    mock_storage,
):
    mock_ingestion_service.ingest.return_value = (
        "source=entsoe/dataset=actual_load/country=DE/"
        "period=2025-01/extraction_id=test/data/data.xml"
    )

    runner = EntsoeBronzeRunner(
        ingestion_service=mock_ingestion_service,
        storage=mock_storage,
        request_delay_seconds=1.0,
    )

    start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end_date = datetime(2025, 2, 1, tzinfo=timezone.utc)

    with patch(
        "energy_intelligence.ingestion.entsoe.runner.time.sleep"
    ) as sleep:
        runner.run(
            dataset_name="actual_load",
            countries=["DE"],
            start_date=start_date,
            end_date=end_date,
        )

    # There is only one extraction, so no delay is necessary.
    sleep.assert_not_called()
