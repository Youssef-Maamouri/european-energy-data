
import os
from dataclasses import dataclass
from pathlib import Path
from energy_intelligence.common.exceptions import ConfigurationError
from dotenv import load_dotenv


# Locate the project root and load its .env file.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = PROJECT_ROOT / ".env"

load_dotenv(ENV_FILE)


def get_bool(name: str, default: bool = False) -> bool:
    """Convert an environment variable into a boolean."""
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in ("true", "1", "yes", "on")


@dataclass(frozen=True)
class Settings:
    # Application
    app_env: str = os.getenv("APP_ENV", "development")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    # ENTSO-E
    entsoe_api_token: str | None = os.getenv("ENTSOE_API_TOKEN") or None

    # Object storage
    storage_provider: str = os.getenv("STORAGE_PROVIDER", "minio").lower()
    storage_endpoint_url: str | None = (
        os.getenv("STORAGE_ENDPOINT_URL") or None
    )
    storage_region: str = os.getenv("STORAGE_REGION", "us-east-1")
    storage_access_key: str | None = (
        os.getenv("STORAGE_ACCESS_KEY") or None
    )
    storage_secret_key: str | None = (
        os.getenv("STORAGE_SECRET_KEY") or None
    )
    storage_addressing_style: str = os.getenv(
        "STORAGE_ADDRESSING_STYLE", "path"
    )

    # Storage buckets
    bronze_bucket: str = os.getenv(
        "STORAGE_BRONZE_BUCKET", "energy-bronze"
    )
    silver_bucket: str = os.getenv(
        "STORAGE_SILVER_BUCKET", "energy-silver"
    )
    gold_bucket: str = os.getenv(
        "STORAGE_GOLD_BUCKET", "energy-gold"
    )

    def __post_init__(self):
        if self.storage_provider not in ("minio", "aws"):
            raise ValueError(
                "STORAGE_PROVIDER must be either 'minio' or 'aws'."
            )

        if self.storage_provider == "minio" and not self.storage_endpoint_url:
            raise ValueError(
                "STORAGE_ENDPOINT_URL is required when using MinIO."
            )

        if bool(self.storage_access_key) != bool(self.storage_secret_key):
            raise ValueError(
                "Storage access key and secret key must be provided together."
            )

        if self.storage_addressing_style not in (
            "auto", "path", "virtual"
        ):
            raise ValueError(
                "Invalid STORAGE_ADDRESSING_STYLE."
            )
        valid_log_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

        if self.log_level.upper() not in valid_log_levels:
            raise ConfigurationError(
                f"Invalid LOG_LEVEL: {self.log_level}"
            )

# Application-wide settings instance
settings = Settings()
