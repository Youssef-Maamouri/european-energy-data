
import hashlib
import json
from datetime import datetime, timezone

import pytest

from energy_intelligence.ingestion.entsoe.metadata import (
    build_extraction_metadata,
    build_metadata_object_key,
    calculate_sha256,
)


@pytest.fixture
def raw_data():
    return b"<xml>test data</xml>"


@pytest.fixture
def extraction_dates():
    return (
        datetime(2025, 1, 1, tzinfo=timezone.utc),
        datetime(2025, 2, 1, tzinfo=timezone.utc),
    )


def test_calculate_sha256(raw_data):
    expected = hashlib.sha256(raw_data).hexdigest()

    assert calculate_sha256(raw_data) == expected


def test_build_metadata_object_key():
    data_key = (
        "source=entsoe/dataset=actual_load/country=DE/"
        "period=2025-01/extraction_id=20261127T150000Z/"
        "data/data.xml"
    )

    expected = (
        "source=entsoe/dataset=actual_load/country=DE/"
        "period=2025-01/extraction_id=20261127T150000Z/"
        "metadata/metadata.json"
    )

    assert build_metadata_object_key(data_key) == expected


def test_build_metadata_object_key_rejects_invalid_key():
    with pytest.raises(ValueError):
        build_metadata_object_key("invalid/path.xml")


def test_build_extraction_metadata(raw_data, extraction_dates):
    start_date, end_date = extraction_dates

    metadata_bytes = build_extraction_metadata(
        source="entsoe",
        dataset="actual_load",
        country="DE",
        period="2025-01",
        extraction_id="20261127T150000Z",
        object_key="example/data/data.xml",
        raw_data=raw_data,
        start_date=start_date,
        end_date=end_date,
        request_parameters={
            "documentType": "A65",
            "processType": "A16",
        },
        downloaded_at=datetime(
            2026, 11, 27, 15, 0, tzinfo=timezone.utc
        ),
    )

    metadata = json.loads(metadata_bytes.decode("utf-8"))

    assert metadata["source"] == "entsoe"
    assert metadata["dataset"] == "actual_load"
    assert metadata["country"] == "DE"
    assert metadata["period"] == "2025-01"
    assert metadata["status"] == "SUCCESS"

    assert metadata["data"]["file_name"] == "data.xml"
    assert metadata["data"]["object_key"] == "example/data/data.xml"
    assert metadata["data"]["file_size_bytes"] == len(raw_data)

    assert metadata["data"]["checksum_sha256"] == (
        hashlib.sha256(raw_data).hexdigest()
    )

    assert metadata["request"]["start_date"] == (
        "2025-01-01T00:00:00+00:00"
    )
    assert metadata["request"]["end_date"] == (
        "2025-02-01T00:00:00+00:00"
    )
    assert metadata["request"]["parameters"]["documentType"] == "A65"


def test_build_extraction_metadata_uses_current_time(
    raw_data,
    extraction_dates,
):
    start_date, end_date = extraction_dates

    metadata_bytes = build_extraction_metadata(
        source="entsoe",
        dataset="actual_load",
        country="DE",
        period="2025-01",
        extraction_id="test-id",
        object_key="example/data/data.xml",
        raw_data=raw_data,
        start_date=start_date,
        end_date=end_date,
        request_parameters={},
    )

    metadata = json.loads(metadata_bytes.decode("utf-8"))

    downloaded_at = datetime.fromisoformat(
        metadata["downloaded_at"]
    )

    assert downloaded_at.tzinfo is not None
