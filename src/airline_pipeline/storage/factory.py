"""Factory for constructing the configured Storage backend."""

from airline_pipeline.config.settings import Settings
from airline_pipeline.storage.base import Storage
from airline_pipeline.storage.local import LocalStorage
from airline_pipeline.storage.s3 import S3Storage
from airline_pipeline.utils.exceptions import ConfigError


def get_storage(settings: Settings) -> Storage:
    """Instantiate the Storage backend specified in pipeline settings."""
    backend = settings.storage.backend
    if backend == "local":
        return LocalStorage(root=settings.storage.base_path)
    if backend == "s3":
        return S3Storage(
            bucket=settings.storage.bucket,
            prefix=settings.storage.prefix,
            endpoint_url=settings.storage.endpoint_url,
        )
    raise ConfigError(f"Unsupported storage backend: '{backend}'.")
