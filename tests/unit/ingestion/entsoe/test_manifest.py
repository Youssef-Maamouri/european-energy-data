
import json
from datetime import datetime, timedelta, timezone

import pytest

from energy_intelligence.ingestion.entsoe.manifest import (
    build_manifest_object_key,
    build_run_manifest,
    generate_run_id,
)
from energy_intelligence.ingestion.entsoe.runner import (
    ExtractionResult,
    ExtractionStatus,
    IngestionRunResult,
    IngestionRunStatus,
)


@pytest.fixture
def run_timestamps():
    started_at = datetime(2026, 11, 27, 15, 0, tzinfo=timezone.utc)
    completed_at = datetime(2026, 11, 27, 15, 5, tzinfo=timezone.utc)

    return started_at, completed_at


@pytest.fixture
def successful_run():
    start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end_date = datetime(2025, 2, 1, tzinfo=timezone.utc)

    return IngestionRunResult(
        dataset="actual_load",
        start_date=start_date,
        end_date=end_date,
        results=[
            ExtractionResult(
                country="DE",
                dataset="actual_load",
                period="2025-01",
                start_date=start_date,
                end_date=end_date,
                status=ExtractionStatus.SUCCESS,
                object_key=(
                    "source=entsoe/dataset=actual_load/"
                    "country=DE/period=2025-01/"
                    "extraction_id=123/data/data.xml"
                ),
            )
        ],
    )


def test_generate_run_id_uses_utc_timestamp(run_timestamps):
    started_at, _ = run_timestamps

    run_id = generate_run_id(started_at)

    assert run_id == "20261127T150000000000Z"


def test_generate_run_id_rejects_naive_datetime():
    naive_datetime = datetime(2026, 11, 27, 15, 0)

    with pytest.raises(ValueError, match="timezone-aware"):
        generate_run_id(naive_datetime)


def test_generate_run_id_generates_unique_ids():
    first = datetime(2026, 11, 27, 15, 0, 0, 100, tzinfo=timezone.utc)
    second = datetime(2026, 11, 27, 15, 0, 0, 200, tzinfo=timezone.utc)

    assert generate_run_id(first) != generate_run_id(second)


def test_build_manifest_object_key():
    run_id = "20261127T150000000000Z"

    object_key = build_manifest_object_key(run_id)

    assert object_key == (
        "_metadata/ingestion_runs/"
        "run_id=20261127T150000000000Z/manifest.json"
    )


def test_build_manifest_object_key_rejects_empty_run_id():
    with pytest.raises(ValueError, match="Run ID"):
        build_manifest_object_key("")


def test_build_run_manifest_successful_run(
    successful_run,
    run_timestamps,
):
    started_at, completed_at = run_timestamps
    run_id = "20261127T150000000000Z"

    manifest_bytes = build_run_manifest(
        run_result=successful_run,
        run_id=run_id,
        started_at=started_at,
        completed_at=completed_at,
    )

    manifest = json.loads(manifest_bytes.decode("utf-8"))

    assert manifest["schema_version"] == "1.0"
    assert manifest["source"] == "entsoe"
    assert manifest["run_id"] == run_id

    assert manifest["started_at"] == started_at.isoformat()
    assert manifest["completed_at"] == completed_at.isoformat()
    assert manifest["duration_seconds"] == 300

    assert manifest["dataset"] == "actual_load"

    assert manifest["requested_range"]["start_date"] == (
        successful_run.start_date.isoformat()
    )
    assert manifest["requested_range"]["end_date"] == (
        successful_run.end_date.isoformat()
    )

    assert manifest["status"] == "SUCCESS"

    assert manifest["summary"] == {
        "total": 1,
        "successful": 1,
        "failed": 0,
    }

    assert len(manifest["extractions"]) == 1

    extraction = manifest["extractions"][0]

    assert extraction["country"] == "DE"
    assert extraction["dataset"] == "actual_load"
    assert extraction["period"] == "2025-01"
    assert extraction["status"] == "SUCCESS"
    assert extraction["object_key"] == successful_run.results[0].object_key
    assert extraction["error"] is None


def test_build_manifest_includes_failed_extractions(
    run_timestamps,
):
    started_at, completed_at = run_timestamps

    start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end_date = datetime(2025, 2, 1, tzinfo=timezone.utc)

    run_result = IngestionRunResult(
        dataset="actual_load",
        start_date=start_date,
        end_date=end_date,
        results=[
            ExtractionResult(
                country="DE",
                dataset="actual_load",
                period="2025-01",
                start_date=start_date,
                end_date=end_date,
                status=ExtractionStatus.SUCCESS,
                object_key="data/de-january.xml",
            ),
            ExtractionResult(
                country="FR",
                dataset="actual_load",
                period="2025-01",
                start_date=start_date,
                end_date=end_date,
                status=ExtractionStatus.FAILED,
                error="SourceConnectionError: Connection timed out.",
            ),
        ],
    )

    manifest_bytes = build_run_manifest(
        run_result=run_result,
        run_id="test-run",
        started_at=started_at,
        completed_at=completed_at,
    )

    manifest = json.loads(manifest_bytes.decode("utf-8"))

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
        "SourceConnectionError: Connection timed out."
    )


def test_build_manifest_with_all_failed_extractions(
    run_timestamps,
):
    started_at, completed_at = run_timestamps

    start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end_date = datetime(2025, 2, 1, tzinfo=timezone.utc)

    run_result = IngestionRunResult(
        dataset="actual_load",
        start_date=start_date,
        end_date=end_date,
        results=[
            ExtractionResult(
                country="DE",
                dataset="actual_load",
                period="2025-01",
                start_date=start_date,
                end_date=end_date,
                status=ExtractionStatus.FAILED,
                error="API unavailable",
            )
        ],
    )

    manifest_bytes = build_run_manifest(
        run_result=run_result,
        run_id="failed-run",
        started_at=started_at,
        completed_at=completed_at,
    )

    manifest = json.loads(manifest_bytes.decode("utf-8"))

    assert manifest["status"] == "FAILED"
    assert manifest["summary"]["total"] == 1
    assert manifest["summary"]["successful"] == 0
    assert manifest["summary"]["failed"] == 1


def test_build_manifest_rejects_naive_timestamps(
    successful_run,
):
    started_at = datetime(2026, 11, 27, 15, 0)
    completed_at = datetime(
        2026, 11, 27, 15, 5, tzinfo=timezone.utc
    )

    with pytest.raises(ValueError, match="timezone-aware"):
        build_run_manifest(
            run_result=successful_run,
            run_id="test-run",
            started_at=started_at,
            completed_at=completed_at,
        )


def test_build_manifest_rejects_completion_before_start(
    successful_run,
):
    started_at = datetime(2026, 11, 27, 15, 5, tzinfo=timezone.utc)
    completed_at = datetime(2026, 11, 27, 15, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="precede start time"):
        build_run_manifest(
            run_result=successful_run,
            run_id="test-run",
            started_at=started_at,
            completed_at=completed_at,
        )


def test_build_manifest_rejects_empty_run_id(
    successful_run,
    run_timestamps,
):
    started_at, completed_at = run_timestamps

    with pytest.raises(ValueError, match="Run ID"):
        build_run_manifest(
            run_result=successful_run,
            run_id="",
            started_at=started_at,
            completed_at=completed_at,
        )
