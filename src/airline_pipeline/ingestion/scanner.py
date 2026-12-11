"""Source directory scanner and dataset pattern matching."""

from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import PurePosixPath

from airline_pipeline.config.settings import Settings
from airline_pipeline.ingestion.checksum import sha256_of
from airline_pipeline.ingestion.registry import (
    FileClassification,
    ProcessedFileRegistry,
)
from airline_pipeline.storage.base import Storage
from airline_pipeline.utils.exceptions import IngestionError
from airline_pipeline.utils.logging_setup import get_logger

DATASET_PATTERNS: dict[str, str] = {
    "flights_*.csv": "flights",
    "airports*.csv": "airports",
}

logger = get_logger(__name__)


@dataclass
class IngestItem:
    """Metadata for a discovered source CSV file."""

    dataset: str
    filename: str
    source_key: str
    sha256: str
    classification: FileClassification
    raw_key: str | None = None


def _match_dataset(filename: str) -> str | None:
    """Return the dataset name matching filename, or None if unmatched."""
    for pattern, dataset in DATASET_PATTERNS.items():
        if fnmatch(filename, pattern):
            return dataset
    return None


def scan_source(
    storage: Storage,
    settings: Settings,
    registry: ProcessedFileRegistry,
) -> list[IngestItem]:
    """Scan settings.paths.source_dir for recognized dataset CSVs."""
    source_dir = settings.paths.source_dir.strip("/")
    source_prefix = f"{source_dir}/"

    if not storage.dir_exists(source_prefix):
        raise IngestionError(f"Source directory '{source_prefix}' does not exist.")

    keys = storage.list(source_prefix)
    if not keys:
        logger.warning(
            "Source directory is empty.",
            extra={"source_dir": source_prefix},
        )
        return []

    items: list[IngestItem] = []
    for key in keys:
        filename = PurePosixPath(key).name
        dataset = _match_dataset(filename)
        if dataset is None:
            logger.warning(
                "Ignoring source file matching no dataset pattern.",
                extra={"source_key": key, "file_name": filename},
            )
            continue

        digest = sha256_of(storage, key)
        classification = registry.classify(dataset, filename, digest)
        items.append(
            IngestItem(
                dataset=dataset,
                filename=filename,
                source_key=key,
                sha256=digest,
                classification=classification,
            )
        )

    return items
