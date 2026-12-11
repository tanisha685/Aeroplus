"""Processed file registry backed by JSON in Storage."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from airline_pipeline.storage.base import Storage
from airline_pipeline.storage.helpers import read_json, write_json
from airline_pipeline.utils.exceptions import IngestionError, StorageError

REGISTRY_VERSION = 1
DEFAULT_REGISTRY_FILENAME = "processed_files.json"


class FileClassification(StrEnum):
    """Classification of a discovered source file relative to prior runs."""

    NEW = "NEW"
    UNCHANGED = "UNCHANGED"
    CHANGED = "CHANGED"


class ProcessedFileRegistry:
    """Persistent JSON registry tracking processed source files and checksums."""

    def __init__(
        self,
        storage: Storage,
        registry_key: str = f"meta/{DEFAULT_REGISTRY_FILENAME}",
    ) -> None:
        """Load an existing registry from storage or initialize an empty one."""
        self._storage = storage
        self._key = registry_key
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        """Read and validate the registry JSON; empty if missing, error if corrupt."""
        if not self._storage.exists(self._key):
            return {"version": REGISTRY_VERSION, "files": {}}

        try:
            payload = read_json(self._storage, self._key)
        except StorageError as exc:
            raise IngestionError(
                f"Corrupt processed file registry at '{self._key}': {exc}"
            ) from exc

        if not isinstance(payload, dict):
            raise IngestionError(
                f"Corrupt processed file registry at '{self._key}': "
                "expected top-level JSON object."
            )

        if payload.get("version") != REGISTRY_VERSION:
            raise IngestionError(
                f"Corrupt processed file registry at '{self._key}': "
                f"unsupported version {payload.get('version')!r}."
            )

        files = payload.get("files")
        if not isinstance(files, dict):
            raise IngestionError(
                f"Corrupt processed file registry at '{self._key}': "
                "'files' must be a JSON object."
            )

        for entry_key, entry in files.items():
            if (
                not isinstance(entry_key, str)
                or not isinstance(entry, dict)
                or not isinstance(entry.get("sha256"), str)
                or not isinstance(entry.get("status"), str)
            ):
                raise IngestionError(
                    f"Corrupt processed file registry at '{self._key}': "
                    f"invalid entry for {entry_key!r}."
                )

        return payload

    @staticmethod
    def _entry_key(dataset: str, filename: str) -> str:
        return f"{dataset}/{filename}"

    def classify(
        self,
        dataset: str,
        filename: str,
        sha256: str,
    ) -> FileClassification:
        """Classify a source file as NEW, UNCHANGED, or CHANGED."""
        files: dict[str, dict[str, Any]] = self._data["files"]
        entry = files.get(self._entry_key(dataset, filename))
        if entry is None or entry.get("status") != "processed":
            return FileClassification.NEW
        if entry.get("sha256") == sha256:
            return FileClassification.UNCHANGED
        return FileClassification.CHANGED

    def mark_processed(
        self,
        dataset: str,
        filename: str,
        sha256: str,
        run_id: str,
        row_count: int,
        raw_key: str,
    ) -> None:
        """Record a file as processed and atomically persist the registry."""
        self._data["files"][self._entry_key(dataset, filename)] = {
            "sha256": sha256,
            "status": "processed",
            "processed_at": datetime.now(UTC).isoformat(),
            "run_id": run_id,
            "row_count": row_count,
            "raw_key": raw_key,
        }
        write_json(self._storage, self._key, self._data)
