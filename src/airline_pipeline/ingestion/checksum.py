"""Streaming SHA-256 checksum calculation via Storage."""

import hashlib

from airline_pipeline.storage.base import Storage
from airline_pipeline.utils.exceptions import IngestionError

DEFAULT_CHUNK_SIZE = 8 * 1024 * 1024  # 8 MiB


def sha256_of(
    storage: Storage,
    key: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> str:
    """Compute the SHA-256 hex digest of key by streaming in chunks."""
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be positive, got {chunk_size}.")

    digest = hashlib.sha256()
    try:
        with storage.open_read(key) as handle:
            while chunk := handle.read(chunk_size):
                digest.update(chunk)
    except Exception as exc:
        raise IngestionError(
            f"Failed to compute SHA-256 checksum for '{key}': {exc}"
        ) from exc

    return digest.hexdigest()
