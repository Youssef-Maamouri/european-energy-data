
import hashlib
import json
from datetime import datetime, timezone
from typing import Any


def calculate_sha256(data: bytes) -> str:
    """
    Calculate the SHA-256 checksum of raw data.

    Args:
        data: Raw bytes to hash.

    Returns:
        Hexadecimal SHA-256 checksum.
    """
    return hashlib.sha256(data).hexdigest()


def build_extraction_metadata(
    *,
    source: str,
    dataset: str,
    country: str,
    period: str,
    extraction_id: str,
    object_key: str,
    raw_data: bytes,
    start_date: datetime,
    end_date: datetime,
    request_parameters: dict[str, Any],
    downloaded_at: datetime | None = None,
) -> bytes:
    """
    Build a JSON metadata document for one Bronze extraction.

    The metadata describes the raw file without modifying it.

    Returns:
        UTF-8 encoded JSON bytes ready for object storage.
    """
    if downloaded_at is None:
        downloaded_at = datetime.now(timezone.utc)

    metadata = {
        "source": source,
        "dataset": dataset,
        "country": country,
        "period": period,
        "extraction_id": extraction_id,
        "downloaded_at": downloaded_at.astimezone(
            timezone.utc
        ).isoformat(),
        "status": "SUCCESS",
        "data": {
            "file_name": "data.xml",
            "object_key": object_key,
            "content_type": "application/xml",
            "file_size_bytes": len(raw_data),
            "checksum_sha256": calculate_sha256(raw_data),
        },
        "request": {
            "start_date": start_date.astimezone(
                timezone.utc
            ).isoformat(),
            "end_date": end_date.astimezone(
                timezone.utc
            ).isoformat(),
            "parameters": request_parameters,
        },
    }

    return json.dumps(
        metadata,
        indent=4,
        ensure_ascii=False,
    ).encode("utf-8")

def build_metadata_object_key(data_object_key: str) -> str:
    """
    Derive the metadata object key from the XML object key.

    Expected XML suffix:
        /data/data.xml

    Resulting metadata suffix:
        /metadata/metadata.json
    """
    expected_suffix = "/data/data.xml"

    if not data_object_key.endswith(expected_suffix):
        raise ValueError(
            f"Unexpected Bronze data object key: {data_object_key}"
        )

    return (
        data_object_key.removesuffix(expected_suffix)
        + "/metadata/metadata.json"
    )
