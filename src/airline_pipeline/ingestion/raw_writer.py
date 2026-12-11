"""Idempotent raw-zone file landing via Storage."""

from datetime import UTC, date, datetime
from pathlib import PurePosixPath

from airline_pipeline.ingestion.scanner import IngestItem
from airline_pipeline.storage.base import Storage


def build_raw_filename(filename: str, sha256: str) -> str:
    """Build `<stem>__<first 8 chars of sha256><ext>` raw filename."""
    path = PurePosixPath(filename)
    return f"{path.stem}__{sha256[:8]}{path.suffix}"


def write_raw(
    storage: Storage,
    item: IngestItem,
    raw_dir: str = "raw",
    ingest_date: date | None = None,
) -> str:
    """Copy an IngestItem into the raw zone if not already present, returning key."""
    raw_root = raw_dir.strip("/")
    dataset_prefix = f"{raw_root}/{item.dataset}/"
    target_filename = build_raw_filename(item.filename, item.sha256)

    for existing_key in storage.list(dataset_prefix):
        if PurePosixPath(existing_key).name == target_filename:
            return existing_key

    effective_date = (
        ingest_date if ingest_date is not None else datetime.now(UTC).date()
    )
    dst_key = (
        f"{raw_root}/{item.dataset}/"
        f"ingest_date={effective_date.isoformat()}/{target_filename}"
    )

    if storage.exists(dst_key):
        return dst_key

    storage.copy(item.source_key, dst_key)
    return dst_key
