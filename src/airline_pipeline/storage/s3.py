"""S3-compatible object storage backend built on s3fs/fsspec."""

from posixpath import dirname
from typing import Any, BinaryIO

import s3fs
from fsspec import AbstractFileSystem

from airline_pipeline.storage.base import Storage, validate_storage_key
from airline_pipeline.utils.exceptions import ConfigError, StorageError


class S3Storage(Storage):
    """S3-compatible Storage implementation using s3fs or an injected fsspec fs."""

    def __init__(
        self,
        bucket: str | None,
        prefix: str = "",
        endpoint_url: str | None = None,
        fs: AbstractFileSystem | None = None,
    ) -> None:
        """Initialize S3Storage, validating that bucket is configured."""
        if not bucket or not bucket.strip():
            raise ConfigError("S3 storage backend requires a non-empty 'bucket'.")

        self._bucket = bucket.strip().strip("/")
        self._prefix = prefix.strip().strip("/")
        self._endpoint_url = endpoint_url

        if fs is not None:
            self._fs = fs
        else:
            try:
                client_kwargs: dict[str, Any] = {}
                if endpoint_url:
                    client_kwargs["endpoint_url"] = endpoint_url
                self._fs = s3fs.S3FileSystem(
                    client_kwargs=client_kwargs or None,
                )
            except Exception as exc:
                raise StorageError(
                    f"Failed to initialize S3 storage for bucket '{self._bucket}': "
                    f"{exc}"
                ) from exc

    @property
    def bucket(self) -> str:
        """Return the configured S3 bucket name."""
        return self._bucket

    @property
    def prefix(self) -> str:
        """Return the normalized base key prefix inside the bucket."""
        return self._prefix

    def _base_root(self) -> str:
        """Return the bucket/prefix root path in fsspec format."""
        if self._prefix:
            return f"{self._bucket}/{self._prefix}"
        return self._bucket

    def _full_path(self, key: str) -> str:
        """Validate key and map it to an fsspec bucket/prefix/key path."""
        normalized = validate_storage_key(key, allow_empty=False)
        return f"{self._base_root()}/{normalized}"

    def _ensure_parent_dir(self, full_path: str) -> None:
        """Create parent path for filesystems that require explicit directories."""
        parent = dirname(full_path)
        if parent and parent != self._bucket:
            self._fs.makedirs(parent, exist_ok=True)

    def exists(self, key: str) -> bool:
        """Return True if an object exists at key."""
        path = self._full_path(key)
        try:
            return bool(self._fs.isfile(path))
        except Exception as exc:
            raise StorageError(
                f"Failed to check existence of key '{key}': {exc}"
            ) from exc

    def dir_exists(self, prefix: str) -> bool:
        """Return True if any directory or objects exist at prefix."""
        normalized = validate_storage_key(prefix, allow_empty=True).rstrip("/")
        base_root = self._base_root()
        target = f"{base_root}/{normalized}" if normalized else base_root
        try:
            return bool(self._fs.exists(target))
        except Exception as exc:
            raise StorageError(
                f"Failed to check prefix existence '{prefix}': {exc}"
            ) from exc

    def open_read(self, key: str) -> BinaryIO:
        """Open key for streamed binary reading in chunks."""
        path = self._full_path(key)
        try:
            return self._fs.open(path, "rb")  # type: ignore[return-value]
        except Exception as exc:
            raise StorageError(
                f"Failed to open key '{key}' for reading: {exc}"
            ) from exc

    def read_bytes(self, key: str) -> bytes:
        """Read and return raw bytes from key."""
        path = self._full_path(key)
        try:
            with self._fs.open(path, "rb") as handle:
                return bytes(handle.read())
        except Exception as exc:
            raise StorageError(f"Failed to read key '{key}': {exc}") from exc

    def write_bytes(self, key: str, data: bytes) -> None:
        """Write raw bytes to key."""
        path = self._full_path(key)
        try:
            self._ensure_parent_dir(path)
            with self._fs.open(path, "wb") as handle:
                handle.write(data)
        except Exception as exc:
            raise StorageError(f"Failed to write key '{key}': {exc}") from exc

    def atomic_write_bytes(self, key: str, data: bytes) -> None:
        """Write raw bytes to key; a single S3 object PUT is atomic by design."""
        self.write_bytes(key, data)

    def list(self, prefix: str = "") -> list[str]:
        """Return sorted relative file keys under prefix recursively."""
        normalized_prefix = validate_storage_key(prefix, allow_empty=True)
        base_root = self._base_root()
        try:
            if not self._fs.exists(base_root):
                return []
            found = self._fs.find(base_root)
            root_slash = f"{base_root}/"
            keys: list[str] = []
            for item in found:
                clean_item = str(item).lstrip("/")
                if clean_item.startswith(root_slash):
                    rel = clean_item[len(root_slash) :]
                    if rel and rel.startswith(normalized_prefix):
                        keys.append(rel)
            return sorted(keys)
        except Exception as exc:
            raise StorageError(
                f"Failed to list keys with prefix '{prefix}': {exc}"
            ) from exc

    def delete(self, key: str) -> None:
        """Delete key if present; no-op if missing."""
        path = self._full_path(key)
        try:
            if self._fs.isfile(path):
                self._fs.rm(path)
        except FileNotFoundError:
            return
        except Exception as exc:
            raise StorageError(f"Failed to delete key '{key}': {exc}") from exc

    def copy(self, src: str, dst: str) -> None:
        """Copy an object from src key to dst key."""
        src_path = self._full_path(src)
        dst_path = self._full_path(dst)
        try:
            if not self._fs.isfile(src_path):
                raise FileNotFoundError(f"Source key '{src}' does not exist.")
            self._ensure_parent_dir(dst_path)
            self._fs.cp_file(src_path, dst_path)
        except Exception as exc:
            raise StorageError(f"Failed to copy key '{src}' to '{dst}': {exc}") from exc

    def move(self, src: str, dst: str) -> None:
        """Move an object from src key to dst key."""
        src_path = self._full_path(src)
        dst_path = self._full_path(dst)
        try:
            if not self._fs.isfile(src_path):
                raise FileNotFoundError(f"Source key '{src}' does not exist.")
            self._ensure_parent_dir(dst_path)
            self._fs.cp_file(src_path, dst_path)
            self._fs.rm(src_path)
        except Exception as exc:
            raise StorageError(f"Failed to move key '{src}' to '{dst}': {exc}") from exc
