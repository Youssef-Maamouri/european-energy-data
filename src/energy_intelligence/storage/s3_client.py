import boto3
from botocore.config import Config

from energy_intelligence.config.settings import settings



def create_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.storage_endpoint_url,
        region_name=settings.storage_region,
        aws_access_key_id=settings.storage_access_key,
        aws_secret_access_key=settings.storage_secret_key,
        config=Config(
            s3={
                "addressing_style": settings.storage_addressing_style
            }
        ),
    )