"""Abstract storage interface and shared key validation."""

import ntpath
from abc import ABC, abstractmethod
from pathlib import PurePosixPath
from typing import BinaryIO

from airline_pipeline.utils.exceptions import StorageError


def validate_storage_key(key: str, *, allow_empty: bool = False) -> str:
    """Validate and normalize a forward-slash relative storage key."""
    if not isinstance(key, str):
        raise StorageError(f"Storage key must be a string, got {type(key).__name__}.")

    if key == "":
        if allow_empty:
            return ""
        raise StorageError("Storage key must not be empty.")

    if "\\" in key:
        raise StorageError(
            f"Invalid storage key '{key}': backslashes are not allowed; "
            "use forward slashes."
        )

    if key.startswith("/"):
        raise StorageError(
            f"Invalid storage key '{key}': absolute paths are not allowed."
        )

    drive, _ = ntpath.splitdrive(key)
    if drive or ":" in key.split("/", maxsplit=1)[0]:
        raise StorageError(
            f"Invalid storage key '{key}': drive prefixes are not allowed."
        )

    parts = PurePosixPath(key).parts
    if ".." in parts or "." in parts:
        raise StorageError(
            f"Invalid storage key '{key}': path traversal segments are not allowed."
        )

    if not allow_empty and key.endswith("/"):
        raise StorageError(
            f"Invalid storage key '{key}': key must reference a file, not a directory."
        )

    return key


class Storage(ABC):
    """Abstract object/file storage interface with forward-slash relative keys."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True if the object at key exists."""

    @abstractmethod
    def dir_exists(self, prefix: str) -> bool:
        """Return True if the directory or prefix exists."""

    @abstractmethod
    def open_read(self, key: str) -> BinaryIO:
        """Open key for streamed binary reading in chunks."""

    @abstractmethod
    def read_bytes(self, key: str) -> bytes:
        """Read and return raw bytes stored at key."""

    @abstractmethod
    def write_bytes(self, key: str, data: bytes) -> None:
        """Write raw bytes to key."""

    @abstractmethod
    def atomic_write_bytes(self, key: str, data: bytes) -> None:
        """Write raw bytes to key atomically so readers never see a partial file."""

    @abstractmethod
    def list(self, prefix: str = "") -> list[str]:
        """Return sorted relative file keys matching prefix recursively."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete key if present; ignore if missing."""

    @abstractmethod
    def copy(self, src: str, dst: str) -> None:
        """Copy an object from src key to dst key."""

    @abstractmethod
    def move(self, src: str, dst: str) -> None:
        """Move an object from src key to dst key."""
