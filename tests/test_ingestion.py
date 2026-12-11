"""Tests for incremental ingestion, checksum, registry, scanner, and raw writer."""

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from airline_pipeline.config.settings import PathsSettings, Settings, StorageSettings
from airline_pipeline.ingestion.checksum import sha256_of
from airline_pipeline.ingestion.registry import (
    FileClassification,
    ProcessedFileRegistry,
)
from airline_pipeline.ingestion.service import ingest
from airline_pipeline.storage.local import LocalStorage
from airline_pipeline.utils.exceptions import IngestionError
from airline_pipeline.utils.run_context import RunContext


def _make_settings(base_path: Path) -> Settings:
    return Settings(
        storage=StorageSettings(backend="local", base_path=str(base_path)),
        paths=PathsSettings(
            source_dir="source",
            raw="raw",
            quarantine="quarantine",
            curated="curated",
            meta="meta",
        ),
    )


def test_sha256_of_streams_chunks(tmp_path: Path) -> None:
    """sha256_of matches full-content SHA-256 while reading in small chunks."""
    storage = LocalStorage(tmp_path)
    payload = b"col1,col2\n1,2\n3,4\n" * 100
    storage.write_bytes("source/flights_2025_01.csv", payload)

    digest = sha256_of(storage, "source/flights_2025_01.csv", chunk_size=17)
    assert digest == hashlib.sha256(payload).hexdigest()


def test_first_run_and_unchanged_second_run(tmp_path: Path) -> None:
    """First run lands NEW files; after mark_processed, second run skips them."""
    storage = LocalStorage(tmp_path)
    settings = _make_settings(tmp_path)
    flights_bytes = b"Year,FlightDate\n2025,2025-01-01\n"
    airports_bytes = b"id,ident\n1,KJFK\n"

    storage.write_bytes("source/flights_2025_01.csv", flights_bytes)
    storage.write_bytes("source/airports.csv", airports_bytes)

    ctx1 = RunContext(source="source")
    items1 = ingest(storage, settings, ctx1, ingest_date=date(2025, 1, 15))

    assert len(items1) == 2
    by_name = {item.filename: item for item in items1}
    assert by_name["flights_2025_01.csv"].dataset == "flights"
    assert by_name["flights_2025_01.csv"].classification == FileClassification.NEW
    assert by_name["airports.csv"].dataset == "airports"
    assert by_name["airports.csv"].classification == FileClassification.NEW

    flights_raw = by_name["flights_2025_01.csv"].raw_key
    airports_raw = by_name["airports.csv"].raw_key
    assert flights_raw is not None
    assert airports_raw is not None
    assert flights_raw.startswith(
        "raw/flights/ingest_date=2025-01-15/flights_2025_01__"
    )
    assert flights_raw.endswith(".csv")
    assert storage.read_bytes(flights_raw) == flights_bytes
    assert storage.read_bytes(airports_raw) == airports_bytes

    # Ingest must NOT mark processed; registry should still be absent.
    assert storage.exists("meta/processed_files.json") is False

    # Downstream stage marks files processed.
    registry = ProcessedFileRegistry(storage, "meta/processed_files.json")
    for item in items1:
        assert item.raw_key is not None
        registry.mark_processed(
            dataset=item.dataset,
            filename=item.filename,
            sha256=item.sha256,
            run_id=ctx1.run_id,
            row_count=1,
            raw_key=item.raw_key,
        )

    # Second run: all files UNCHANGED, no new raw files.
    ctx2 = RunContext(source="source")
    items2 = ingest(storage, settings, ctx2, ingest_date=date(2025, 1, 16))
    assert items2 == []
    assert sorted(storage.list("raw/")) == sorted([flights_raw, airports_raw])


def test_modified_file_is_changed_and_keeps_old_raw_copy(tmp_path: Path) -> None:
    """Re-delivered file with changed content is CHANGED and gets a new raw copy."""
    storage = LocalStorage(tmp_path)
    settings = _make_settings(tmp_path)
    storage.write_bytes("source/flights_2025_01.csv", b"Year\n2025\n")

    ctx1 = RunContext(source="source")
    first_items = ingest(storage, settings, ctx1, ingest_date=date(2025, 1, 15))
    assert len(first_items) == 1
    first_raw = first_items[0].raw_key
    assert first_raw is not None

    registry = ProcessedFileRegistry(storage, "meta/processed_files.json")
    registry.mark_processed(
        dataset=first_items[0].dataset,
        filename=first_items[0].filename,
        sha256=first_items[0].sha256,
        run_id=ctx1.run_id,
        row_count=1,
        raw_key=first_raw,
    )

    # Corrected re-delivery with different bytes.
    new_bytes = b"Year\n2025\n2025\n"
    storage.write_bytes("source/flights_2025_01.csv", new_bytes)

    ctx2 = RunContext(source="source")
    second_items = ingest(storage, settings, ctx2, ingest_date=date(2025, 1, 16))
    assert len(second_items) == 1
    assert second_items[0].classification == FileClassification.CHANGED
    second_raw = second_items[0].raw_key
    assert second_raw is not None
    assert second_raw != first_raw
    assert storage.read_bytes(second_raw) == new_bytes
    assert storage.list("raw/flights/") == sorted([first_raw, second_raw])


def test_crash_safety_reuses_existing_raw_file(tmp_path: Path) -> None:
    """Re-running ingest after a crash before mark_processed creates no duplicate."""
    storage = LocalStorage(tmp_path)
    settings = _make_settings(tmp_path)
    storage.write_bytes("source/flights_2025_01.csv", b"Year\n2025\n")

    items1 = ingest(
        storage,
        settings,
        RunContext(source="source"),
        ingest_date=date(2025, 1, 15),
    )
    assert len(items1) == 1
    raw_key_1 = items1[0].raw_key

    # Crash before mark_processed; retry on a later date.
    items2 = ingest(
        storage,
        settings,
        RunContext(source="source"),
        ingest_date=date(2025, 1, 16),
    )
    assert len(items2) == 1
    assert items2[0].classification == FileClassification.NEW
    assert items2[0].raw_key == raw_key_1
    assert storage.list("raw/flights/") == [raw_key_1]


def test_unmatched_files_ignored_with_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Files not matching dataset patterns are ignored with a warning log."""
    storage = LocalStorage(tmp_path)
    settings = _make_settings(tmp_path)
    storage.write_bytes("source/notes.txt", b"ignore me")
    storage.write_bytes("source/weather_2025.csv", b"a,b\n1,2\n")
    storage.write_bytes("source/airports_v2.csv", b"id,ident\n1,KLAX\n")

    items = ingest(
        storage,
        settings,
        RunContext(source="source"),
        ingest_date=date(2025, 1, 15),
    )

    assert [item.filename for item in items] == ["airports_v2.csv"]
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    warnings = [entry for entry in lines if entry["level"] == "WARNING"]
    ignored_names = {w.get("file_name") for w in warnings}
    assert {"notes.txt", "weather_2025.csv"}.issubset(ignored_names)


def test_empty_source_dir_warns_and_returns_empty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Empty source directory logs a warning and returns an empty list."""
    storage = LocalStorage(tmp_path)
    (tmp_path / "source").mkdir()
    settings = _make_settings(tmp_path)

    items = ingest(
        storage,
        settings,
        RunContext(source="source"),
        ingest_date=date(2025, 1, 15),
    )

    assert items == []
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    assert any(entry["level"] == "WARNING" for entry in lines)


def test_corrupt_and_missing_registry_behavior(tmp_path: Path) -> None:
    """Missing registry starts empty; corrupt registry raises IngestionError."""
    storage = LocalStorage(tmp_path)
    empty_reg = ProcessedFileRegistry(storage, "meta/processed_files.json")
    assert (
        empty_reg.classify("flights", "flights_2025_01.csv", "abc")
        == FileClassification.NEW
    )

    storage.write_bytes("meta/processed_files.json", b"{corrupt json")
    with pytest.raises(IngestionError, match="Corrupt processed file registry"):
        ProcessedFileRegistry(storage, "meta/processed_files.json")

    storage.write_bytes(
        "meta/processed_files.json",
        json.dumps({"version": 99, "files": {}}).encode("utf-8"),
    )
    with pytest.raises(IngestionError, match="unsupported version"):
        ProcessedFileRegistry(storage, "meta/processed_files.json")


def test_missing_source_dir_raises_ingestion_error(tmp_path: Path) -> None:
    """Missing source directory raises IngestionError."""
    storage = LocalStorage(tmp_path)
    settings = _make_settings(tmp_path)

    with pytest.raises(IngestionError, match="does not exist"):
        ingest(storage, settings, RunContext(source="source"))
