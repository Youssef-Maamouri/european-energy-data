
import pytest
from unittest.mock import MagicMock
from botocore.exceptions import ClientError

from energy_intelligence.common.exceptions import StorageError
from energy_intelligence.storage.object_storage import ObjectStorage


@pytest.fixture
def mock_s3_client():
    """Creates a fake S3 client without connecting to MinIO or AWS."""
    return MagicMock()


@pytest.fixture
def storage(mock_s3_client):
    """Creates an ObjectStorage instance using the fake S3 client."""
    return ObjectStorage(client=mock_s3_client)


def test_upload_bytes(storage, mock_s3_client):
    data = b"<energy>100</energy>"

    storage.upload_bytes(
        data=data,
        bucket_name="energy-bronze",
        object_key="entsoe/load/DE/2024/data.xml",
        content_type="application/xml",
    )

    mock_s3_client.put_object.assert_called_once_with(
        Bucket="energy-bronze",
        Key="entsoe/load/DE/2024/data.xml",
        Body=data,
        ContentType="application/xml",
    )


def test_upload_file(storage, mock_s3_client, tmp_path):
    file_path = tmp_path / "data.xml"
    file_path.write_bytes(b"<energy>100</energy>")

    storage.upload_file(
        file_path=file_path,
        bucket_name="energy-bronze",
        object_key="test/data.xml",
    )

    mock_s3_client.upload_file.assert_called_once_with(
        str(file_path), "energy-bronze", "test/data.xml"
    )


def test_upload_file_missing_file(storage):
    with pytest.raises(StorageError):
        storage.upload_file(
            file_path="does_not_exist.xml",
            bucket_name="energy-bronze",
            object_key="test/data.xml",
        )


def test_download_file(storage, mock_s3_client, tmp_path):
    destination = tmp_path / "downloads" / "data.xml"

    storage.download_file(
        bucket_name="energy-bronze",
        object_key="test/data.xml",
        destination_path=destination,
    )

    assert destination.parent.exists()

    mock_s3_client.download_file.assert_called_once_with(
        "energy-bronze", "test/data.xml", str(destination)
    )


def test_get_object(storage, mock_s3_client):
    expected_content = b"<energy>100</energy>"

    mock_body = MagicMock()
    mock_body.read.return_value = expected_content
    mock_s3_client.get_object.return_value = {"Body": mock_body}

    result = storage.get_object(
        bucket_name="energy-bronze",
        object_key="test/data.xml",
    )

    assert result == expected_content
    mock_body.close.assert_called_once()


def test_object_exists_true(storage, mock_s3_client):
    result = storage.object_exists(
        bucket_name="energy-bronze",
        object_key="test/data.xml",
    )

    assert result is True


def test_object_exists_false(storage, mock_s3_client):
    mock_s3_client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}},
        "HeadObject",
    )

    result = storage.object_exists(
        bucket_name="energy-bronze",
        object_key="missing/data.xml",
    )

    assert result is False


def test_object_exists_permission_error(storage, mock_s3_client):
    mock_s3_client.head_object.side_effect = ClientError(
        {"Error": {"Code": "403", "Message": "Access Denied"}},
        "HeadObject",
    )

    with pytest.raises(StorageError):
        storage.object_exists(
            bucket_name="energy-bronze",
            object_key="private/data.xml",
        )


def test_list_objects(storage, mock_s3_client):
    mock_paginator = MagicMock()

    mock_paginator.paginate.return_value = [
        {
            "Contents": [
                {"Key": "file1.xml"},
                {"Key": "file2.xml"},
            ]
        },
        {
            "Contents": [
                {"Key": "file3.xml"},
            ]
        },
    ]

    mock_s3_client.get_paginator.return_value = mock_paginator

    result = storage.list_objects(
        bucket_name="energy-bronze",
        prefix="entsoe/load/DE/2024/",
    )

    assert result == ["file1.xml", "file2.xml", "file3.xml"]


def test_same_client_is_reused(mock_s3_client):
    storage = ObjectStorage(client=mock_s3_client)

    assert storage.client is mock_s3_client

    storage.upload_bytes(
        data=b"test",
        bucket_name="energy-bronze",
        object_key="test/file.xml",
    )

    storage.object_exists(
        bucket_name="energy-bronze",
        object_key="test/file.xml",
    )

    assert storage.client is mock_s3_client
