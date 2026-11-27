
import json
from datetime import datetime, timezone

import pytest

from energy_intelligence.config.settings import settings
from energy_intelligence.ingestion.entsoe.bronze_ingestion import (
    EntsoeBronzeIngestion,
)
from energy_intelligence.ingestion.entsoe.runner import (
    EntsoeBronzeRunner,
    IngestionRunStatus,
)
from energy_intelligence.storage.object_storage import ObjectStorage
from energy_intelligence.storage.storage_initializer import StorageInitializer


@pytest.mark.integration
def test_entsoe_bronze_runner_uploads_manifest_to_minio():
    """
    Verify one real ENTSO-E extraction and its run manifest in MinIO.

    Requires:
    - A valid ENTSO-E API token.
    - A running MinIO instance.
    - Valid storage credentials.
    """
    if not settings.entsoe_api_token:
        pytest.skip("ENTSO-E API token is not configured.")

    storage = ObjectStorage()

    initializer = StorageInitializer(object_storage=storage)
    initializer.initialize_buckets()

    start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end_date = datetime(2025, 1, 2, tzinfo=timezone.utc)

    # Inject the same storage object into both services.
    with EntsoeBronzeIngestion(storage=storage) as ingestion:
        runner = EntsoeBronzeRunner(
            ingestion_service=ingestion,
            storage=storage,
            request_delay_seconds=0,
        )

        result = runner.run(
            dataset_name="actual_load",
            countries=["DE"],
            start_date=start_date,
            end_date=end_date,
        )

    # Verify the overall run.
    assert result.status == IngestionRunStatus.SUCCESS
    assert result.total == 1
    assert result.successful == 1
    assert result.failed == 0

    assert result.run_id
    assert result.manifest_object_key is not None

    # Verify the manifest exists in MinIO.
    assert storage.object_exists(
        bucket_name=settings.bronze_bucket,
        object_key=result.manifest_object_key,
    )

    manifest_bytes = storage.get_object(
        bucket_name=settings.bronze_bucket,
        object_key=result.manifest_object_key,
    )

    manifest = json.loads(manifest_bytes.decode("utf-8"))

    assert manifest["run_id"] == result.run_id
    assert manifest["source"] == "entsoe"
    assert manifest["dataset"] == "actual_load"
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
    assert extraction["status"] == "SUCCESS"

    data_object_key = extraction["object_key"]

    assert data_object_key.endswith("/data/data.xml")

    # Verify the XML object exists.
    assert storage.object_exists(
        bucket_name=settings.bronze_bucket,
        object_key=data_object_key,
    )

    # Verify its companion metadata object exists.
    metadata_object_key = (
        data_object_key.removesuffix("/data/data.xml")
        + "/metadata/metadata.json"
    )

    assert storage.object_exists(
        bucket_name=settings.bronze_bucket,
        object_key=metadata_object_key,
    )

    metadata_bytes = storage.get_object(
        bucket_name=settings.bronze_bucket,
        object_key=metadata_object_key,
    )

    metadata = json.loads(metadata_bytes.decode("utf-8"))

    assert metadata["country"] == "DE"
    assert metadata["dataset"] == "actual_load"
    assert metadata["status"] == "SUCCESS"
