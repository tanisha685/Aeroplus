"""Execution context tracking for pipeline runs."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class RunContext:
    """Tracks metadata and row-level counters for a single pipeline run."""

    source: str = ""
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    rows_read: int = 0
    rows_valid: int = 0
    rows_quarantined: int = 0
    rows_written: int = 0

    def _validate_increment(self, count: int) -> None:
        if count < 0:
            raise ValueError(f"Increment count must be non-negative, got {count}.")

    def increment_read(self, count: int = 1) -> None:
        """Increment the rows_read counter by count."""
        self._validate_increment(count)
        self.rows_read += count

    def increment_valid(self, count: int = 1) -> None:
        """Increment the rows_valid counter by count."""
        self._validate_increment(count)
        self.rows_valid += count

    def increment_quarantined(self, count: int = 1) -> None:
        """Increment the rows_quarantined counter by count."""
        self._validate_increment(count)
        self.rows_quarantined += count

    def increment_written(self, count: int = 1) -> None:
        """Increment the rows_written counter by count."""
        self._validate_increment(count)
        self.rows_written += count

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation of the context."""
        return {
            "run_id": self.run_id,
            "started_at": self.started_at.isoformat(),
            "source": self.source,
            "rows_read": self.rows_read,
            "rows_valid": self.rows_valid,
            "rows_quarantined": self.rows_quarantined,
            "rows_written": self.rows_written,
        }
