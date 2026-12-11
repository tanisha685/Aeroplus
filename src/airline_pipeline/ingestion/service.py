"""Incremental ingestion orchestration service."""

from datetime import date

from airline_pipeline.config.settings import Settings
from airline_pipeline.ingestion.raw_writer import write_raw
from airline_pipeline.ingestion.registry import (
    DEFAULT_REGISTRY_FILENAME,
    FileClassification,
    ProcessedFileRegistry,
)
from airline_pipeline.ingestion.scanner import IngestItem, scan_source
from airline_pipeline.storage.base import Storage
from airline_pipeline.utils.logging_setup import (
    bind_run_id,
    get_logger,
    reset_run_id,
)
from airline_pipeline.utils.run_context import RunContext

logger = get_logger(__name__)


def ingest(
    storage: Storage,
    settings: Settings,
    run_context: RunContext,
    ingest_date: date | None = None,
) -> list[IngestItem]:
    """Scan source files, land NEW/CHANGED files in raw, and return items to process."""
    token = bind_run_id(run_context.run_id)
    try:
        meta_dir = settings.paths.meta.strip("/")
        registry_key = f"{meta_dir}/{DEFAULT_REGISTRY_FILENAME}"
        registry = ProcessedFileRegistry(storage, registry_key=registry_key)

        scanned_items = scan_source(storage, settings, registry)

        new_count = 0
        changed_count = 0
        unchanged_count = 0
        to_process: list[IngestItem] = []

        for item in scanned_items:
            if item.classification == FileClassification.UNCHANGED:
                unchanged_count += 1
                continue

            if item.classification == FileClassification.NEW:
                new_count += 1
            elif item.classification == FileClassification.CHANGED:
                changed_count += 1

            raw_key = write_raw(
                storage,
                item,
                raw_dir=settings.paths.raw,
                ingest_date=ingest_date,
            )
            item.raw_key = raw_key
            to_process.append(item)

        logger.info(
            "Ingestion scan completed.",
            extra={
                "scanned": len(scanned_items),
                "new": new_count,
                "changed": changed_count,
                "unchanged": unchanged_count,
            },
        )
        return to_process
    finally:
        reset_run_id(token)
