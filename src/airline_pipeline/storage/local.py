"""Local filesystem storage backend."""

import os
import shutil
import tempfile
from pathlib import Path
from typing import BinaryIO

from airline_pipeline.storage.base import Storage, validate_storage_key
from airline_pipeline.utils.exceptions import StorageError


class LocalStorage(Storage):
    """Filesystem-backed Storage rooted at a base directory."""

    def __init__(self, root: str | Path) -> None:
        """Initialize LocalStorage rooted at the given directory."""
        try:
            self._root = Path(root).resolve()
            self._root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(
                f"Failed to initialize local storage root '{root}': {exc}"
            ) from exc

    @property
    def root(self) -> Path:
        """Return the resolved storage root directory."""
        return self._root

    def _resolve_key(self, key: str) -> Path:
        """Validate key and resolve it inside the storage root."""
        normalized = validate_storage_key(key, allow_empty=False)
        candidate = (self._root / normalized).resolve()
        if not candidate.is_relative_to(self._root) or candidate == self._root:
            raise StorageError(
                f"Invalid storage key '{key}': resolves outside storage root."
            )
        return candidate

    def exists(self, key: str) -> bool:
        """Return True if a file exists at key."""
        target = self._resolve_key(key)
        return target.is_file()

    def dir_exists(self, prefix: str) -> bool:
        """Return True if the directory for prefix exists inside storage root."""
        normalized = validate_storage_key(prefix, allow_empty=True).rstrip("/")
        if normalized == "":
            return self._root.is_dir()
        candidate = (self._root / normalized).resolve()
        if not candidate.is_relative_to(self._root):
            raise StorageError(
                f"Invalid storage prefix '{prefix}': resolves outside storage root."
            )
        return candidate.is_dir()

    def open_read(self, key: str) -> BinaryIO:
        """Open key for streamed binary reading in chunks."""
        target = self._resolve_key(key)
        try:
            return target.open("rb")
        except OSError as exc:
            raise StorageError(
                f"Failed to open key '{key}' for reading: {exc}"
            ) from exc

    def read_bytes(self, key: str) -> bytes:
        """Read and return raw bytes from key."""
        target = self._resolve_key(key)
        try:
            return target.read_bytes()
        except OSError as exc:
            raise StorageError(f"Failed to read key '{key}': {exc}") from exc

    def write_bytes(self, key: str, data: bytes) -> None:
        """Write raw bytes to key, creating parent directories as needed."""
        target = self._resolve_key(key)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        except OSError as exc:
            raise StorageError(f"Failed to write key '{key}': {exc}") from exc

    def atomic_write_bytes(self, key: str, data: bytes) -> None:
        """Write to a temp file in the target directory and os.replace into place."""
        target = self._resolve_key(key)
        tmp_path: Path | None = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, raw_tmp_path = tempfile.mkstemp(
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=target.parent,
            )
            tmp_path = Path(raw_tmp_path)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
            tmp_path = None
        except Exception as exc:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise StorageError(
                f"Failed to atomically write key '{key}': {exc}"
            ) from exc

    def list(self, prefix: str = "") -> list[str]:
        """Return sorted relative file keys under root matching prefix."""
        normalized_prefix = validate_storage_key(prefix, allow_empty=True)
        try:
            keys: list[str] = []
            for path in self._root.rglob("*"):
                if path.is_file():
                    rel = path.relative_to(self._root).as_posix()
                    if rel.startswith(normalized_prefix):
                        keys.append(rel)
            return sorted(keys)
        except OSError as exc:
            raise StorageError(
                f"Failed to list keys with prefix '{prefix}': {exc}"
            ) from exc

    def delete(self, key: str) -> None:
        """Delete the file at key if it exists; no-op if missing."""
        target = self._resolve_key(key)
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Failed to delete key '{key}': {exc}") from exc

    def copy(self, src: str, dst: str) -> None:
        """Copy file from src key to dst key."""
        src_path = self._resolve_key(src)
        dst_path = self._resolve_key(dst)
        try:
            if not src_path.is_file():
                raise FileNotFoundError(f"Source key '{src}' does not exist.")
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_path, dst_path)
        except OSError as exc:
            raise StorageError(f"Failed to copy key '{src}' to '{dst}': {exc}") from exc

    def move(self, src: str, dst: str) -> None:
        """Move file from src key to dst key."""
        src_path = self._resolve_key(src)
        dst_path = self._resolve_key(dst)
        try:
            if not src_path.is_file():
                raise FileNotFoundError(f"Source key '{src}' does not exist.")
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src_path, dst_path)
        except OSError as exc:
            raise StorageError(f"Failed to move key '{src}' to '{dst}': {exc}") from exc
