"""Structured JSON logging with correlation IDs and secret redaction."""

from __future__ import annotations

import contextvars
import json
import logging
import sys
import uuid
from datetime import UTC, datetime
from typing import Any

from redwatch.utils.redaction import redact_data, redact_secrets

_correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "redwatch_correlation_id",
    default="",
)


def get_correlation_id() -> str:
    """Return the active correlation ID, generating one if unset."""
    cid = _correlation_id_var.get()
    if not cid:
        cid = uuid.uuid4().hex[:16]
        _correlation_id_var.set(cid)
    return cid


def set_correlation_id(correlation_id: str | None = None) -> str:
    """Set (or generate) a correlation ID for the current execution context."""
    cid = correlation_id or uuid.uuid4().hex[:16]
    _correlation_id_var.set(cid)
    return cid


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with redaction."""

    _RESERVED = frozenset(
        {
            "args",
            "asctime",
            "created",
            "exc_info",
            "exc_text",
            "filename",
            "funcName",
            "levelname",
            "levelno",
            "lineno",
            "module",
            "msecs",
            "message",
            "msg",
            "name",
            "pathname",
            "process",
            "processName",
            "relativeCreated",
            "stack_info",
            "thread",
            "threadName",
            "taskName",
        }
    )

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": get_correlation_id(),
            "message": redact_secrets(record.getMessage()),
        }
        for key, value in record.__dict__.items():
            if key not in self._RESERVED and not key.startswith("_"):
                payload[key] = redact_data(value)
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


class RedactingFormatter(logging.Formatter):
    """Plain-text log formatter that scrubs credentials and tokens."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record))


def configure_logging(level: str = "INFO", *, json_format: bool = True) -> None:
    """Configure root redwatch logger."""
    root = logging.getLogger("redwatch")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    if json_format:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            RedactingFormatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
    root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the redwatch namespace."""
    if name.startswith("redwatch"):
        return logging.getLogger(name)
    return logging.getLogger(f"redwatch.{name}")
