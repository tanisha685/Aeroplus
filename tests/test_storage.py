"""Tests for LocalStorage, S3Storage, factory, and JSON/Parquet helpers."""

import os
import uuid
from pathlib import Path

import pandas as pd
import pytest
from fsspec.implementations.memory import MemoryFileSystem

from airline_pipeline.config.settings import Settings, StorageSettings
from airline_pipeline.storage.base import Storage
from airline_pipeline.storage.factory import get_storage
from airline_pipeline.storage.helpers import (
    read_json,
    read_parquet,
    write_json,
    write_parquet,
)
from airline_pipeline.storage.local import LocalStorage
from airline_pipeline.storage.s3 import S3Storage
from airline_pipeline.utils.exceptions import ConfigError, StorageError


def _make_storage(backend: str, tmp_path: Path) -> Storage:
    if backend == "local":
        return LocalStorage(tmp_path / "store")
    fs = MemoryFileSystem()
    return S3Storage(
        bucket=f"test-bucket-{uuid.uuid4().hex}",
        prefix="aero",
        fs=fs,
    )


@pytest.mark.parametrize("backend", ["local", "s3"])
def test_storage_crud_list_copy_move(backend: str, tmp_path: Path) -> None:
    """Both LocalStorage and S3Storage support standard CRUD, list, copy, and move."""
    storage = _make_storage(backend, tmp_path)

    assert storage.exists("raw/flights/a.txt") is False
    storage.write_bytes("raw/flights/a.txt", b"hello")
    assert storage.exists("raw/flights/a.txt") is True
    assert storage.read_bytes("raw/flights/a.txt") == b"hello"

    storage.atomic_write_bytes("raw/flights/sub/b.txt", b"world")
    storage.write_bytes("curated/c.txt", b"done")

    assert storage.list() == [
        "curated/c.txt",
        "raw/flights/a.txt",
        "raw/flights/sub/b.txt",
    ]
    assert storage.list("raw/flights") == [
        "raw/flights/a.txt",
        "raw/flights/sub/b.txt",
    ]

    storage.copy("raw/flights/a.txt", "raw/flights/a_copy.txt")
    assert storage.exists("raw/flights/a.txt") is True
    assert storage.read_bytes("raw/flights/a_copy.txt") == b"hello"

    storage.move("raw/flights/a_copy.txt", "archive/a_moved.txt")
    assert storage.exists("raw/flights/a_copy.txt") is False
    assert storage.read_bytes("archive/a_moved.txt") == b"hello"

    storage.delete("archive/a_moved.txt")
    assert storage.exists("archive/a_moved.txt") is False
    storage.delete("missing/does_not_exist.txt")


@pytest.mark.parametrize("backend", ["local", "s3"])
def test_missing_key_raises_storage_error(backend: str, tmp_path: Path) -> None:
    """Reading, copying, or moving a missing key raises StorageError with the key."""
    storage = _make_storage(backend, tmp_path)

    with pytest.raises(StorageError, match="missing/file.bin"):
        storage.read_bytes("missing/file.bin")

    with pytest.raises(StorageError, match="missing/src.bin"):
        storage.copy("missing/src.bin", "dst.bin")

    with pytest.raises(StorageError, match="missing/src.bin"):
        storage.move("missing/src.bin", "dst.bin")


def test_local_atomic_write_cleanup_and_preservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Atomic writes leave no temp files on success or failure and preserve old data."""
    storage = LocalStorage(tmp_path / "store")
    key = "meta/state.json"

    storage.atomic_write_bytes(key, b"original")
    target_dir = (tmp_path / "store" / "meta").resolve()
    assert [p.name for p in target_dir.iterdir()] == ["state.json"]

    def failing_replace(
        src: str | os.PathLike[str], dst: str | os.PathLike[str]
    ) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", failing_replace)

    with pytest.raises(StorageError, match="meta/state.json"):
        storage.atomic_write_bytes(key, b"partial-new")

    assert [p.name for p in target_dir.iterdir()] == ["state.json"]
    assert storage.read_bytes(key) == b"original"


@pytest.mark.parametrize(
    "bad_key",
    [
        "../x",
        "/etc/passwd",
        "a/../../x",
        "a\\b.txt",
        "C:/secret.txt",
        "",
        "raw/",
    ],
)
def test_local_storage_blocks_path_traversal(bad_key: str, tmp_path: Path) -> None:
    """Path traversal, absolute paths, and malformed keys raise StorageError."""
    storage = LocalStorage(tmp_path / "store")

    with pytest.raises(StorageError):
        storage.write_bytes(bad_key, b"nope")

    with pytest.raises(StorageError):
        storage.exists(bad_key)


def test_s3_storage_missing_bucket_raises_config_error() -> None:
    """S3Storage raises ConfigError when bucket is missing or blank."""
    with pytest.raises(ConfigError):
        S3Storage(bucket=None)

    with pytest.raises(ConfigError):
        S3Storage(bucket="   ")


def test_get_storage_factory(tmp_path: Path) -> None:
    """get_storage returns LocalStorage or S3Storage matching Settings."""
    local_settings = Settings(
        storage=StorageSettings(backend="local", base_path=str(tmp_path))
    )
    local_backend = get_storage(local_settings)
    assert isinstance(local_backend, LocalStorage)
    assert local_backend.root == tmp_path.resolve()

    s3_settings = Settings(
        storage=StorageSettings(
            backend="s3",
            bucket="aeroplus-data",
            prefix="prod",
            endpoint_url="http://localhost:9000",
        )
    )
    s3_backend = get_storage(s3_settings)
    assert isinstance(s3_backend, S3Storage)
    assert s3_backend.bucket == "aeroplus-data"
    assert s3_backend.prefix == "prod"

    bad_s3_settings = Settings(storage=StorageSettings(backend="s3", bucket=None))
    with pytest.raises(ConfigError):
        get_storage(bad_s3_settings)


@pytest.mark.parametrize("backend", ["local", "s3"])
def test_json_and_parquet_helpers_round_trip(backend: str, tmp_path: Path) -> None:
    """JSON and Parquet helpers round-trip structured data, nulls, and dtypes."""
    storage = _make_storage(backend, tmp_path)

    payload = {"run_id": "abc-123", "rows": 2, "errors": None, "tags": ["a", "b"]}
    write_json(storage, "meta/run.json", payload)
    assert read_json(storage, "meta/run.json") == payload

    storage.write_bytes("meta/bad.json", b"{not valid json")
    with pytest.raises(StorageError, match="meta/bad.json"):
        read_json(storage, "meta/bad.json")

    df = pd.DataFrame(
        {
            "flight_id": pd.Series([101, 102, 103], dtype="int64"),
            "dep_time": pd.Series([800, pd.NA, 1430], dtype="Int64"),
            "delay": pd.Series([-3.5, None, 12.0], dtype="float64"),
            "carrier": pd.Series(["AA", None, "DL"], dtype="string"),
            "cancelled": pd.Series([False, True, False], dtype="bool"),
            "flight_date": pd.to_datetime(["2025-01-01", "2025-01-02", None]),
        }
    )

    write_parquet(storage, "curated/flights.parquet", df)
    loaded = read_parquet(storage, "curated/flights.parquet")

    pd.testing.assert_frame_equal(loaded, df)


@pytest.mark.parametrize("backend", ["local", "s3"])
def test_open_read_supports_chunked_reads(backend: str, tmp_path: Path) -> None:
    """open_read returns a binary stream readable in chunks on both backends."""
    storage = _make_storage(backend, tmp_path)
    payload = b"0123456789abcdef" * 10
    storage.write_bytes("raw/stream.bin", payload)

    assert storage.dir_exists("raw/") is True
    assert storage.dir_exists("nonexistent/") is False

    chunks: list[bytes] = []
    with storage.open_read("raw/stream.bin") as stream:
        while chunk := stream.read(13):
            chunks.append(chunk)

    assert b"".join(chunks) == payload

    with pytest.raises(StorageError, match="raw/missing.bin"):
        storage.open_read("raw/missing.bin")
