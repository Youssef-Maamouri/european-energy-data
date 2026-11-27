
import logging

from botocore.exceptions import ClientError, BotoCoreError

from energy_intelligence.config.settings import settings
from energy_intelligence.storage.object_storage import ObjectStorage

from energy_intelligence.common.exceptions import (
    StorageError,
    StorageConnectionError,
    StoragePermissionError,
    BucketCreationError,
)

logger = logging.getLogger(__name__)


class StorageInitializer:
    """
    Ensures that all required application storage buckets exist.
    """

    def __init__(self, object_storage: ObjectStorage) -> None:
        """Receives the existing ObjectStorage instance."""
        self.object_storage = object_storage

    def _bucket_exists(self, bucket_name: str) -> bool:
        """Checks whether a bucket exists and is accessible."""

        try:
            self.object_storage.client.head_bucket(
                Bucket=bucket_name
            )
            return True

        except ClientError as exc:
            error_code = str(
                exc.response.get("Error", {}).get("Code", "")
            )

            if error_code in {"404", "NoSuchBucket", "NotFound"}:
                return False

            if error_code in {"403", "AccessDenied"}:
                raise StoragePermissionError(
                    f"Permission denied when accessing bucket '{bucket_name}'."
                ) from exc

            raise StorageError(
                f"Failed to check bucket '{bucket_name}'."
            ) from exc

        except BotoCoreError as exc:
            raise StorageConnectionError(
                f"Storage operation failed for bucket '{bucket_name}'."
            ) from exc

    def _create_bucket(self, bucket_name: str) -> None:
        """
        Creates a bucket.

        Handles the case where another worker creates the bucket first.
        """

        try:
            self.object_storage.client.create_bucket(
                Bucket=bucket_name
            )

        except ClientError as exc:
            error_code = str(
                exc.response.get("Error", {}).get("Code", "")
            )

            # Another worker already created the bucket for our account.
            if error_code == "BucketAlreadyOwnedByYou":
                logger.info(
                    "Bucket '%s' was already created by another worker.",
                    bucket_name,
                )
                return

            # We don't have permission to create the bucket.
            if error_code in {"403", "AccessDenied"}:
                raise StoragePermissionError(
                    f"Permission denied when creating bucket '{bucket_name}'."
                ) from exc

            # Any other unexpected S3 error.
            raise BucketCreationError(
                f"Failed to create bucket '{bucket_name}'. "
                f"Storage error: {error_code}"
            ) from exc

        except BotoCoreError as exc:
            raise StorageConnectionError(
                f"Storage connection failed while creating '{bucket_name}'."
            ) from exc

    def _ensure_bucket_exists(self, bucket_name: str) -> None:
        """Checks for a bucket and creates it if it is missing."""

        logger.debug("Checking bucket '%s'.", bucket_name)

        if self._bucket_exists(bucket_name):
            logger.info("Bucket '%s' already exists.", bucket_name)
            return

        self._create_bucket(bucket_name)

        logger.info("Bucket '%s' is ready.", bucket_name)

    def initialize_buckets(self) -> None:
        """Ensures that all configured storage buckets exist."""

        required_buckets = [
            settings.bronze_bucket,
            settings.silver_bucket,
            settings.gold_bucket,
        ]

        logger.info("Starting storage initialization.")

        for bucket_name in required_buckets:
            self._ensure_bucket_exists(bucket_name)

        logger.info("Storage initialization completed successfully.")
