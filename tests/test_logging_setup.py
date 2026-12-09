"""Tests for structured JSON logging setup."""

import json
from datetime import datetime

import pytest

from airline_pipeline.utils.logging_setup import (
    bind_run_id,
    get_logger,
    reset_run_id,
)


def test_structured_log_contains_run_id_and_extra(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Log lines are valid JSON with timestamp, metadata, run_id, and extras."""
    logger = get_logger("airline_pipeline.tests.logging")
    token = bind_run_id("run-12345")
    try:
        logger.info("Ingested batch", extra={"rows": 42, "source": "flights.csv"})
    finally:
        reset_run_id(token)

    captured = capsys.readouterr()
    record = json.loads(captured.out.strip())

    assert record["level"] == "INFO"
    assert record["logger"] == "airline_pipeline.tests.logging"
    assert record["message"] == "Ingested batch"
    assert record["run_id"] == "run-12345"
    assert record["rows"] == 42
    assert record["source"] == "flights.csv"
    parsed_ts = datetime.fromisoformat(record["timestamp"])
    assert parsed_ts.tzinfo is not None


def test_structured_log_omits_run_id_when_unbound(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Log lines omit run_id when no run_id is bound in the context."""
    logger = get_logger("airline_pipeline.tests.unbound")
    token = bind_run_id(None)
    try:
        logger.warning("No run id bound")
    finally:
        reset_run_id(token)

    captured = capsys.readouterr()
    record = json.loads(captured.out.strip())

    assert record["level"] == "WARNING"
    assert "run_id" not in record
