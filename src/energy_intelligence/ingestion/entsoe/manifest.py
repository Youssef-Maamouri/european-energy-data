
import json
from datetime import datetime, timezone
from typing import Any


def generate_run_id(started_at: datetime | None = None) -> str:
    """
    Generate a unique identifier for an ingestion run.

    The identifier uses UTC time with microsecond precision to reduce
    the possibility of collisions between runs.
    """
    if started_at is None:
        started_at = datetime.now(timezone.utc)

    if started_at.tzinfo is None or started_at.utcoffset() is None:
        raise ValueError("Run timestamp must be timezone-aware.")

    return started_at.astimezone(timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )


def build_run_manifest(
    *,
    run_result: Any,
    run_id: str,
    started_at: datetime,
    completed_at: datetime,
) -> bytes:
    """
    Build a JSON manifest describing an entire ingestion run.

    The function is deliberately independent of object storage.
    It receives the completed run result and serializes its information.
    """

    if not run_id.strip():
        raise ValueError("Run ID cannot be empty.")

    for name, value in (
        ("started_at", started_at),
        ("completed_at", completed_at),
    ):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{name} must be timezone-aware.")

    started_at = started_at.astimezone(timezone.utc)
    completed_at = completed_at.astimezone(timezone.utc)

    if completed_at < started_at:
        raise ValueError("Completion time cannot precede start time.")

    extractions = []

    for result in run_result.results:
        extractions.append(
            {
                "country": result.country,
                "dataset": result.dataset,
                "period": result.period,
                "start_date": result.start_date.astimezone(
                    timezone.utc
                ).isoformat(),
                "end_date": result.end_date.astimezone(
                    timezone.utc
                ).isoformat(),
                "status": result.status.value,
                "object_key": result.object_key,
                "error": result.error,
            }
        )

    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "source": "entsoe",
        "run_id": run_id,
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "duration_seconds": (
            completed_at - started_at
        ).total_seconds(),
        "dataset": run_result.dataset,
        "requested_range": {
            "start_date": run_result.start_date.astimezone(
                timezone.utc
            ).isoformat(),
            "end_date": run_result.end_date.astimezone(
                timezone.utc
            ).isoformat(),
        },
        "status": run_result.status.value,
        "summary": {
            "total": run_result.total,
            "successful": run_result.successful,
            "failed": run_result.failed,
        },
        "extractions": extractions,
    }

    return json.dumps(
        manifest,
        indent=4,
        ensure_ascii=False,
    ).encode("utf-8")


def build_manifest_object_key(run_id: str) -> str:
    """Build the MinIO object key for an ingestion run manifest."""

    if not run_id.strip():
        raise ValueError("Run ID cannot be empty.")

    return (
        f"_metadata/ingestion_runs/"
        f"run_id={run_id}/manifest.json"
    )
