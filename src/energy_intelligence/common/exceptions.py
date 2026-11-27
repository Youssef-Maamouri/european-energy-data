
"""
Centralized application exceptions.

All custom exceptions inherit from EnergyIntelligenceError,
allowing application-level code to catch project-specific errors
without depending on implementation details from external libraries.
"""


# ============================================================
# BASE EXCEPTION
# ============================================================

class EnergyIntelligenceError(Exception):
    """Base exception for all application-specific errors."""


# ============================================================
# CONFIGURATION ERRORS
# ============================================================

class ConfigurationError(EnergyIntelligenceError):
    """Raised when application configuration is missing or invalid."""


# ============================================================
# STORAGE ERRORS
# ============================================================

class StorageError(EnergyIntelligenceError):
    """Base exception for object storage-related failures."""


class StorageConnectionError(StorageError):
    """Raised when the application cannot connect to object storage."""


class StorageAuthenticationError(StorageError):
    """Raised when object storage credentials are invalid or rejected."""


class StoragePermissionError(StorageError):
    """Raised when the application lacks permission for a storage operation."""


class BucketError(StorageError):
    """Base exception for bucket-related failures."""


class BucketCreationError(BucketError):
    """Raised when a bucket cannot be created."""


class BucketAccessError(BucketError):
    """Raised when an existing bucket cannot be accessed."""


class ObjectStorageError(StorageError):
    """Raised when an object upload, download, or retrieval fails."""


class ObjectNotFoundError(ObjectStorageError):
    """Raised when a requested object does not exist."""


# ============================================================
# EXTERNAL DATA SOURCE ERRORS
# ============================================================

class SourceAPIError(EnergyIntelligenceError):
    """Base exception for external data source failures."""


class SourceConnectionError(SourceAPIError):
    """Raised when a connection to an external data source fails."""


class SourceAuthenticationError(SourceAPIError):
    """Raised when authentication with an external API fails."""


class SourceRateLimitError(SourceAPIError):
    """Raised when an external API rate limit is exceeded."""


class SourceResponseError(SourceAPIError):
    """Raised when an external API returns an unexpected response."""


class SourceDataError(SourceAPIError):
    """Raised when an external source returns missing or unusable data."""


# ============================================================
# DATA PROCESSING ERRORS
# ============================================================

class DataProcessingError(EnergyIntelligenceError):
    """Base exception for data processing failures."""


class DataValidationError(DataProcessingError):
    """Raised when extracted or transformed data fails validation."""


class DataTransformationError(DataProcessingError):
    """Raised when a data transformation operation fails."""


class DataQualityError(DataProcessingError):
    """Raised when data violates defined quality expectations."""


# ============================================================
# ORCHESTRATION ERRORS
# ============================================================

class PipelineError(EnergyIntelligenceError):
    """Base exception for data pipeline execution failures."""


class PipelineInitializationError(PipelineError):
    """Raised when the pipeline cannot initialize its dependencies."""


class PipelineExecutionError(PipelineError):
    """Raised when a pipeline task or execution fails."""
