"""JSON structured logging setup with contextvar run_id binding."""

import json
import logging
import sys
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any, TextIO

_run_id_var: ContextVar[str | None] = ContextVar(
    "airline_pipeline_run_id", default=None
)

_STANDARD_RECORD_ATTRS: frozenset[str] = frozenset(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys()
) | {"message", "asctime"}


def bind_run_id(run_id: str | None) -> Token[str | None]:
    """Bind a run_id to the current execution context for structured logs."""
    return _run_id_var.set(run_id)


def reset_run_id(token: Token[str | None]) -> None:
    """Restore the previous run_id in the current execution context."""
    _run_id_var.reset(token)


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a LogRecord into a JSON log line."""
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        run_id = _run_id_var.get()
        if run_id is not None:
            payload["run_id"] = run_id

        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


class _StdoutStreamHandler(logging.StreamHandler[TextIO]):
    """StreamHandler that always resolves the current sys.stdout."""

    def __init__(self) -> None:
        super().__init__()

    @property
    def stream(self) -> TextIO:
        """Return the active sys.stdout stream."""
        return sys.stdout

    @stream.setter
    def stream(self, _value: TextIO) -> None:
        """Ignore explicit stream assignments so sys.stdout remains dynamic."""


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Return a logger configured for JSON structured output to stdout."""
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False

    if not any(isinstance(h, _StdoutStreamHandler) for h in logger.handlers):
        handler = _StdoutStreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)

    return logger
