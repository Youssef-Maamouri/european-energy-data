
import logging
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError

from energy_intelligence.common.exceptions import StorageError
from energy_intelligence.storage.s3_client import create_s3_client


logger = logging.getLogger(__name__)


class ObjectStorage:
    """
    Provides a reusable interface for interacting with S3-compatible storage.

    The class supports MinIO and AWS S3 through the same boto3 client.
    One client is created during initialization and reused by all methods.
    """

    def __init__(self, client=None):
        """
        Initializes the storage service.

        Args:
            client: Optional S3 client. If not provided, a client is
                    created using the centralized storage configuration.

        This allows us to inject a mock client during unit testing.
        """
        self.client = (
            client if client is not None else create_s3_client()
        )

    def upload_file(
        self,
        file_path: str | Path,
        bucket_name: str,
        object_key: str,
    ) -> None:
        """
        Uploads a local file to an object-storage bucket.

        Args:
            file_path: Path to the local file.
            bucket_name: Name of the destination bucket.
            object_key: Unique key identifying the object.

        Returns:
            None.

        Raises:
            StorageError: If the file does not exist or the upload fails.
        """
        file_path = Path(file_path)

        if not file_path.is_file():
            raise StorageError(f"File does not exist: {file_path}")

        try:
            self.client.upload_file(
                str(file_path),
                bucket_name,
                object_key,
            )

            logger.info(
                "File uploaded successfully | bucket=%s | key=%s",
                bucket_name,
                object_key,
            )

        except (ClientError, BotoCoreError, OSError) as exc:
            logger.exception(
                "File upload failed | bucket=%s | key=%s",
                bucket_name,
                object_key,
            )
            raise StorageError(
                f"Failed to upload file to bucket '{bucket_name}'."
            ) from exc

    def upload_bytes(
        self,
        data: bytes,
        bucket_name: str,
        object_key: str,
        content_type: str = "application/octet-stream",
    ) -> None:
        """
        Uploads in-memory binary data directly to object storage.

        Useful when an API response is already available in memory
        and does not need to be saved locally first.

        Args:
            data: Binary content to upload.
            bucket_name: Name of the destination bucket.
            object_key: Unique key identifying the object.
            content_type: MIME type of the uploaded content.

        Returns:
            None.

        Raises:
            StorageError: If the upload fails.
        """
        try:
            self.client.put_object(
                Bucket=bucket_name,
                Key=object_key,
                Body=data,
                ContentType=content_type,
            )

            logger.info(
                "Object uploaded successfully | bucket=%s | key=%s",
                bucket_name,
                object_key,
            )

        except (ClientError, BotoCoreError, OSError) as exc:
            logger.exception(
                "Object upload failed | bucket=%s | key=%s",
                bucket_name,
                object_key,
            )
            raise StorageError(
                f"Failed to upload object to bucket '{bucket_name}'."
            ) from exc

    def download_file(
        self,
        bucket_name: str,
        object_key: str,
        destination_path: str | Path,
    ) -> None:
        """
        Downloads an object from storage and saves it locally.

        Creates the destination directory if it does not exist.

        Args:
            bucket_name: Name of the bucket containing the object.
            object_key: Unique key identifying the object.
            destination_path: Local destination path.

        Returns:
            None.

        Raises:
            StorageError: If the download fails.
        """
        destination_path = Path(destination_path)

        try:
            destination_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            self.client.download_file(
                bucket_name,
                object_key,
                str(destination_path),
            )

            logger.info(
                "File downloaded successfully | bucket=%s | key=%s",
                bucket_name,
                object_key,
            )

        except (ClientError, BotoCoreError, OSError) as exc:
            logger.exception(
                "File download failed | bucket=%s | key=%s",
                bucket_name,
                object_key,
            )
            raise StorageError(
                f"Failed to download object from bucket '{bucket_name}'."
            ) from exc

    def get_object(
        self,
        bucket_name: str,
        object_key: str,
    ) -> bytes:
        """
        Retrieves an object's content directly into memory.

        Useful when a downstream process needs to read or process
        an object without saving it to local disk.

        Args:
            bucket_name: Name of the bucket containing the object.
            object_key: Unique key identifying the object.

        Returns:
            The object's content as bytes.

        Raises:
            StorageError: If the object cannot be retrieved.
        """
        try:
            response = self.client.get_object(
                Bucket=bucket_name,
                Key=object_key,
            )

            body = response["Body"]

            try:
                content = body.read()
            finally:
                body.close()

            logger.info(
                "Object retrieved successfully | bucket=%s | key=%s",
                bucket_name,
                object_key,
            )

            return content

        except (ClientError, BotoCoreError, OSError) as exc:
            logger.exception(
                "Object retrieval failed | bucket=%s | key=%s",
                bucket_name,
                object_key,
            )
            raise StorageError(
                f"Failed to retrieve object from bucket '{bucket_name}'."
            ) from exc

    def object_exists(
        self,
        bucket_name: str,
        object_key: str,
    ) -> bool:
        """
        Checks whether an object exists in a storage bucket.

        Uses object metadata without downloading its content.

        Args:
            bucket_name: Name of the bucket containing the object.
            object_key: Unique key identifying the object.

        Returns:
            True if the object exists, False if it does not.

        Raises:
            StorageError: If the check fails for another reason,
                          such as insufficient permissions.
        """
        try:
            self.client.head_object(
                Bucket=bucket_name,
                Key=object_key,
            )

            return True

        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")

            # A missing object is a normal result, not an application error.
            if error_code in ("404", "NoSuchKey", "NotFound"):
                return False

            logger.exception(
                "Failed to check object %s in bucket %s",
                object_key,
                bucket_name,
            )

            raise StorageError(
                f"Could not check object '{object_key}' "
                f"in bucket '{bucket_name}'."
            ) from exc

        except BotoCoreError as exc:
            logger.exception(
                "Storage connection failed while checking object %s",
                object_key,
            )

            raise StorageError(
                f"Could not check object '{object_key}' "
                f"in bucket '{bucket_name}'."
            ) from exc

    def list_objects(
        self,
        bucket_name: str,
        prefix: str = "",
    ) -> list[str]:
        """
        Lists object keys stored in a bucket.

        An optional prefix limits results to objects whose keys
        begin with that prefix.

        Uses a paginator to retrieve all results, including
        objects beyond the first API response page.

        Args:
            bucket_name: Name of the bucket to inspect.
            prefix: Optional prefix used to filter object keys.

        Returns:
            A list containing the keys of all matching objects.

        Raises:
            StorageError: If the listing operation fails.
        """
        try:
            paginator = self.client.get_paginator("list_objects_v2")

            object_keys = []

            # Iterate through every page returned by the storage service.
            for page in paginator.paginate(
                Bucket=bucket_name,
                Prefix=prefix,
            ):
                for obj in page.get("Contents", []):
                    object_keys.append(obj["Key"])

            logger.info(
                "Listed %s objects in bucket %s with prefix '%s'",
                len(object_keys),
                bucket_name,
                prefix,
            )

            return object_keys

        except (ClientError, BotoCoreError) as exc:
            logger.exception(
                "Failed to list objects in bucket %s",
                bucket_name,
            )

            raise StorageError(
                f"Could not list objects in bucket '{bucket_name}'."
            ) from exc
