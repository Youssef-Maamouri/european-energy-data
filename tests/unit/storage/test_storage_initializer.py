
"""
Unit tests for StorageInitializer.

These tests use MagicMock to simulate the S3 client.
No real MinIO connection is required.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import BotoCoreError, ClientError

from energy_intelligence.storage.object_storage import ObjectStorage
import energy_intelligence.storage.storage_initializer as initializer_module

from energy_intelligence.storage.storage_initializer import StorageInitializer
from energy_intelligence.common.exceptions import (
    BucketCreationError,
    StorageConnectionError,
    StoragePermissionError,
)


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------

def make_client_error(error_code: str) -> ClientError:
    """
    Creates a simulated AWS/S3 ClientError.

    This allows us to test how our application handles
    different errors returned by the storage provider.
    """
    return ClientError(
        {
            "Error": {
                "Code": error_code,
                "Message": f"Simulated error: {error_code}",
            }
        },
        "StorageOperation",
    )


# ---------------------------------------------------------
# Fixtures
# ---------------------------------------------------------

@pytest.fixture
def storage_initializer(monkeypatch):
    """
    Creates a StorageInitializer with a mocked S3 client.

    Also provides three test bucket names instead of relying
    on the actual application configuration.
    """

    # Replace application settings with test settings.
    monkeypatch.setattr(
        initializer_module,
        "settings",
        SimpleNamespace(
            bronze_bucket="test-bronze",
            silver_bucket="test-silver",
            gold_bucket="test-gold",
        ),
    )

    # Create a fake object storage instance.
    object_storage = MagicMock()

    # Create the initializer using the fake storage instance.
    initializer = StorageInitializer(object_storage)

    return initializer, object_storage.client


# ---------------------------------------------------------
# Test 1: All buckets already exist
# ---------------------------------------------------------

def test_initialize_buckets_when_buckets_already_exist(
    storage_initializer,
):
    """
    Verifies that existing buckets are not created again.
    """

    initializer, mock_client = storage_initializer

    # Simulate successful head_bucket responses.
    mock_client.head_bucket.return_value = {}

    initializer.initialize_buckets()

    # All three buckets should have been checked.
    assert mock_client.head_bucket.call_count == 3

    # No bucket should have been created.
    mock_client.create_bucket.assert_not_called()


# ---------------------------------------------------------
# Test 2: Buckets are missing
# ---------------------------------------------------------

def test_initialize_buckets_when_buckets_are_missing(
    storage_initializer,
):
    """
    Verifies that missing buckets are created.
    """

    initializer, mock_client = storage_initializer

    # Simulate the storage provider reporting missing buckets.
    mock_client.head_bucket.side_effect = make_client_error("404")

    initializer.initialize_buckets()

    # All three buckets should have been checked.
    assert mock_client.head_bucket.call_count == 3

    # All three missing buckets should have been created.
    assert mock_client.create_bucket.call_count == 3


# ---------------------------------------------------------
# Test 3: Another worker created the bucket first
# ---------------------------------------------------------

def test_initialize_buckets_when_already_owned_by_us(
    storage_initializer,
):
    """
    Verifies that BucketAlreadyOwnedByYou is treated as success.

    This simulates another worker creating each bucket after
    our existence check but before our creation request.
    """

    initializer, mock_client = storage_initializer

    # Simulate all buckets initially being missing.
    mock_client.head_bucket.side_effect = make_client_error("404")

    # Simulate another worker winning the creation race.
    mock_client.create_bucket.side_effect = make_client_error(
        "BucketAlreadyOwnedByYou"
    )

    # This must not raise an exception.
    initializer.initialize_buckets()

    assert mock_client.create_bucket.call_count == 3


# ---------------------------------------------------------
# Test 4: Access denied
# ---------------------------------------------------------

def test_initialize_buckets_when_access_is_denied(
    storage_initializer,
):
    """
    Verifies that access-denied errors are not mistaken
    for missing buckets.
    """

    initializer, mock_client = storage_initializer

    mock_client.head_bucket.side_effect = make_client_error(
        "AccessDenied"
    )

    with pytest.raises(StoragePermissionError):
        initializer.initialize_buckets()

    # Creation must not be attempted.
    mock_client.create_bucket.assert_not_called()


# ---------------------------------------------------------
# Test 5: Unexpected S3 creation error
# ---------------------------------------------------------

def test_initialize_buckets_when_creation_fails(
    storage_initializer,
):
    """
    Verifies that unexpected S3 creation errors are propagated
    as BucketCreationError.
    """

    initializer, mock_client = storage_initializer

    # The buckets are missing.
    mock_client.head_bucket.side_effect = make_client_error("404")

    # But the provider encounters an unexpected creation error.
    mock_client.create_bucket.side_effect = make_client_error(
        "InternalError"
    )

    with pytest.raises(BucketCreationError):
        initializer.initialize_buckets()


# ---------------------------------------------------------
# Test 6: Botocore error
# ---------------------------------------------------------

def test_initialize_buckets_when_storage_connection_fails(
    storage_initializer,
):
    """
    Verifies that BotoCoreError is translated into
    StorageConnectionError.
    """

    initializer, mock_client = storage_initializer

    # The buckets are missing.
    mock_client.head_bucket.side_effect = make_client_error("404")

    # Simulate an SDK/client-side failure.
    mock_client.create_bucket.side_effect = BotoCoreError()

    with pytest.raises(StorageConnectionError):
        initializer.initialize_buckets()
