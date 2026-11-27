
import hashlib
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import pytest

from energy_intelligence.config.settings import settings
from energy_intelligence.ingestion.entsoe.client import EntsoeClient
from energy_intelligence.ingestion.entsoe.bronze_ingestion import (
    EntsoeBronzeIngestion,
)
from energy_intelligence.storage.object_storage import ObjectStorage
from energy_intelligence.storage.storage_initializer import StorageInitializer


class RecordingEntsoeClient(EntsoeClient):
    """
    Real ENTSO-E client that also keeps a copy of the received response.

    This allows the test to compare the original API response with the
    bytes retrieved from MinIO.
    """

    def __init__(self):
        super().__init__()
        self.last_response = None

    def get(self, params: dict[str, str]) -> bytes:
        self.last_response = super().get(params)
        return self.last_response


@pytest.mark.integration
@pytest.mark.parametrize(
    "country_code",
    ["DE", "FR", "ES", "NL"],
)
def test_entsoe_actual_load_is_stored_in_minio(country_code):
    """
    Test the complete ENTSO-E to Bronze ingestion process for each country.

    Verifies:
    - ENTSO-E returns a non-empty XML response.
    - The original XML is stored unchanged in MinIO.
    - The metadata JSON is stored alongside the XML.
    - Both objects belong to the same extraction.
    - Metadata accurately describes the stored XML.

    Requires:
    - A valid ENTSO-E API token.
    - A running MinIO instance.
    """

    if not settings.entsoe_api_token:
        pytest.skip("ENTSO-E API token is not configured.")

    # Use real dependencies, not mocks.
    client = RecordingEntsoeClient()
    storage = ObjectStorage()

    try:
        # Ensure the Bronze bucket exists before ingestion.
        initializer = StorageInitializer(object_storage=storage)
        initializer.initialize_buckets()

        start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end_date = datetime(2025, 1, 2, tzinfo=timezone.utc)

        # Execute the actual ingestion service.
        with EntsoeBronzeIngestion(
            client=client,
            storage=storage,
        ) as ingestion:

            data_object_key = ingestion.ingest(
                dataset_name="actual_load",
                country_code=country_code,
                start_date=start_date,
                end_date=end_date,
            )

        # ---------------------------------------------------------
        # 1. Verify the original XML stored in MinIO.
        # ---------------------------------------------------------

        assert client.last_response is not None
        assert len(client.last_response) > 0

        stored_data = storage.get_object(
            bucket_name=settings.bronze_bucket,
            object_key=data_object_key,
        )

        assert stored_data is not None
        assert len(stored_data) > 0

        # Bronze must preserve the original API response exactly.
        assert stored_data == client.last_response

        # Verify that the response is valid XML.
        root = ET.fromstring(stored_data)

        # ENTSO-E actual load documents should use this root element.
        assert root.tag.endswith("GL_MarketDocument")

        # ---------------------------------------------------------
        # 2. Verify the data object key structure.
        # ---------------------------------------------------------

        expected_prefix = (
            f"source=entsoe/"
            f"dataset=actual_load/"
            f"country={country_code}/"
            f"period=2025-01-01_to_2025-01-02/"
        )

        assert data_object_key.startswith(expected_prefix)
        assert data_object_key.endswith("/data/data.xml")

        # ---------------------------------------------------------
        # 3. Derive and retrieve the metadata object.
        # ---------------------------------------------------------

        extraction_prefix = data_object_key.removesuffix("/data/data.xml")

        metadata_object_key = (
            f"{extraction_prefix}/metadata/metadata.json"
        )

        metadata_bytes = storage.get_object(
            bucket_name=settings.bronze_bucket,
            object_key=metadata_object_key,
        )

        assert metadata_bytes is not None
        assert len(metadata_bytes) > 0

        # Decode the JSON metadata.
        metadata = json.loads(metadata_bytes.decode("utf-8"))

        # ---------------------------------------------------------
        # 4. Verify metadata describes the correct extraction.
        # ---------------------------------------------------------

        assert metadata["source"] == "entsoe"
        assert metadata["dataset"] == "actual_load"
        assert metadata["country"] == country_code
        assert metadata["period"] == "2025-01-01_to_2025-01-02"
        assert metadata["status"] == "SUCCESS"

        # Both objects must belong to the same extraction.
        assert metadata["extraction_id"] in data_object_key

        # ---------------------------------------------------------
        # 5. Verify metadata describes the actual XML object.
        # ---------------------------------------------------------

        data_metadata = metadata["data"]

        assert data_metadata["file_name"] == "data.xml"
        assert data_metadata["object_key"] == data_object_key
        assert data_metadata["content_type"] == "application/xml"

        # Verify the recorded file size.
        assert data_metadata["file_size_bytes"] == len(stored_data)

        # Independently calculate SHA-256 from the retrieved XML.
        actual_checksum = hashlib.sha256(stored_data).hexdigest()

        assert data_metadata["checksum_sha256"] == actual_checksum

        # ---------------------------------------------------------
        # 6. Verify the original extraction request.
        # ---------------------------------------------------------

        request_metadata = metadata["request"]

        assert request_metadata["start_date"] == start_date.isoformat()
        assert request_metadata["end_date"] == end_date.isoformat()

        # Verify that metadata contains the parameters actually sent
        # to the ENTSO-E client.
        assert request_metadata["parameters"] == {
            "documentType": "A65",
            "outBiddingZone_Domain": {
                "DE": "10Y1001A1001A82H",
                "FR": "10YFR-RTE------C",
                "ES": "10YES-REE------0",
                "NL": "10YNL----------L",
            }[country_code],
            "periodStart": "202501010000",
            "periodEnd": "202501020000",
            "processType": "A16",
            "businessType": "A04",
        }

        # ---------------------------------------------------------
        # 7. Verify both objects share the same extraction folder.
        # ---------------------------------------------------------

        assert (
            data_object_key.rsplit("/", 2)[0]
            == metadata_object_key.rsplit("/", 2)[0]
        )

    finally:
        # The ingestion service does not own an injected client.
        # Therefore, we close it explicitly here.
        client.close()
