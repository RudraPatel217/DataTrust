"""Structured JSON logging with automatic redaction of sensitive fields."""

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "token",
    "session_token",
    "reset_token",
    "csrf_token",
    "authorization",
    "cookie",
    "secret",
    "secret_key",
    "api_key",
    "raw_rows",
    "cell_values",
}

BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.=]+", re.IGNORECASE)


def redact_value(key: str, value: Any) -> Any:
    """Redact sensitive values by key name or token patterns."""
    if key.lower() in SENSITIVE_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return BEARER_PATTERN.sub(r"\1[REDACTED]", value)
    if isinstance(value, dict):
        return {k: redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(key, item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON with redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": BEARER_PATTERN.sub(r"\1[REDACTED]", record.getMessage()),
        }
        for field in ("request_id", "user_id", "action", "status_code", "path", "method"):
            val = getattr(record, field, None)
            if val is not None:
                payload[field] = redact_value(field, val)

        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            payload["details"] = redact_value("details", extra_data)

        if record.exc_info and record.levelname in {"ERROR", "CRITICAL"}:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root and application loggers."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    for noisy in ("uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
