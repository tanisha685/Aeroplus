"""Tests for RunContext and pipeline exception hierarchy."""

import json
import uuid
from datetime import UTC

import pytest

from airline_pipeline.utils.exceptions import (
    ConfigError,
    IngestionError,
    PipelineError,
    QualityError,
    SchemaError,
    StorageError,
)
from airline_pipeline.utils.run_context import RunContext


def test_run_context_increments_and_serializes() -> None:
    """RunContext increments counters and produces a JSON-serializable dict."""
    ctx = RunContext(source="data/source/flights.csv")
    assert uuid.UUID(ctx.run_id).version == 4
    assert ctx.started_at.tzinfo == UTC

    ctx.increment_read(100)
    ctx.increment_valid(95)
    ctx.increment_quarantined(5)
    ctx.increment_written(95)

    payload = ctx.to_dict()
    serialized = json.dumps(payload)
    decoded = json.loads(serialized)

    assert decoded["run_id"] == ctx.run_id
    assert decoded["source"] == "data/source/flights.csv"
    assert decoded["rows_read"] == 100
    assert decoded["rows_valid"] == 95
    assert decoded["rows_quarantined"] == 5
    assert decoded["rows_written"] == 95


def test_run_context_rejects_negative_increment() -> None:
    """Negative counter increments raise ValueError."""
    ctx = RunContext(source="test.csv")
    with pytest.raises(ValueError):
        ctx.increment_read(-1)


def test_exception_hierarchy() -> None:
    """All domain exceptions inherit from PipelineError."""
    for exc_cls in (
        ConfigError,
        SchemaError,
        QualityError,
        IngestionError,
        StorageError,
    ):
        assert issubclass(exc_cls, PipelineError)
