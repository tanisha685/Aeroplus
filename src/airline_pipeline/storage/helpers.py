"""Serialization helpers for reading and writing JSON and Parquet via Storage."""

import io
import json
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from airline_pipeline.storage.base import Storage
from airline_pipeline.utils.exceptions import StorageError


def read_json(storage: Storage, key: str) -> Any:
    """Read and parse UTF-8 JSON content from key."""
    raw = storage.read_bytes(key)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StorageError(f"Failed to decode JSON at key '{key}': {exc}") from exc


def write_json(storage: Storage, key: str, data: Any) -> None:
    """Serialize data as UTF-8 JSON and atomically write it to key."""
    try:
        payload = json.dumps(data, indent=2).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise StorageError(f"Failed to serialize JSON for key '{key}': {exc}") from exc
    storage.atomic_write_bytes(key, payload)


def read_parquet(storage: Storage, key: str) -> pd.DataFrame:
    """Read a Parquet object from key into a pandas DataFrame."""
    raw = storage.read_bytes(key)
    try:
        table = pq.read_table(io.BytesIO(raw))
        return table.to_pandas()
    except Exception as exc:
        raise StorageError(f"Failed to read Parquet at key '{key}': {exc}") from exc


def write_parquet(storage: Storage, key: str, df: pd.DataFrame) -> None:
    """Serialize a DataFrame as Parquet via pyarrow and atomically write to key."""
    try:
        table = pa.Table.from_pandas(df, preserve_index=False)
        buffer = io.BytesIO()
        pq.write_table(table, buffer)
        payload = buffer.getvalue()
    except Exception as exc:
        raise StorageError(
            f"Failed to serialize Parquet for key '{key}': {exc}"
        ) from exc
    storage.atomic_write_bytes(key, payload)
