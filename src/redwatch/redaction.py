"""Credential masking and SQL literal redaction utilities."""

from __future__ import annotations

import logging
import re
from typing import Any

_CREDENTIAL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(CREDENTIALS\s+')(?:''|\\.|[^'\\])*(')", re.IGNORECASE | re.DOTALL),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(r'(CREDENTIALS\s+")(?:\\.|[^"\\])*(")', re.IGNORECASE | re.DOTALL),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(r"(ACCESS_KEY_ID\s+')(?:''|\\.|[^'\\])*(')", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(r"(SECRET_ACCESS_KEY\s+')(?:''|\\.|[^'\\])*(')", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(r"(SESSION_TOKEN\s+')(?:''|\\.|[^'\\])*(')", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:/\s@]+:)([^@\s]+)(@)"), r"\1[REDACTED]\3"),
    (
        re.compile(
            r"(\bAuthorization\s*[:=]\s*(?:Bearer|Basic|AWS4-HMAC-SHA256)\s+)[^\s,;\"']+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(\bPASSWORD\s+')(?:''|\\.|[^'\\])*(')", re.IGNORECASE), r"\1[REDACTED]\2"),
    (
        re.compile(
            r"(\b(?:password|db_password|passphrase|secret|client_secret|token|session_token|"
            r"aws_session_token|api_key|apikey|private_key|aws_secret_access_key|"
            r"secret_access_key)\s*[=:]\s*['\"]?)[^\s'\",;]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
)

_STRING_LITERAL_RE = re.compile(r"'(?:''|\\.|[^'\\])*'")
_DOLLAR_LITERAL_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$[\s\S]*?\$\1\$")


def mask_secrets(text: str) -> str:
    """Mask passwords, AWS keys, connection URIs, and tokens in arbitrary text."""
    result = text
    for pattern, replacement in _CREDENTIAL_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def redact_sql(
    sql: str | None,
    *,
    redact_literals: bool = True,
    max_length: int = 1000,
) -> str:
    """Scrub secrets and optionally string literals from SQL query text."""
    if not sql:
        return ""
    cleaned = mask_secrets(sql)
    if redact_literals:
        cleaned = _STRING_LITERAL_RE.sub("'[REDACTED]'", cleaned)
        cleaned = _DOLLAR_LITERAL_RE.sub("$$[REDACTED]$$", cleaned)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_length:
        return cleaned[: max_length - 3] + "..."
    return cleaned


def mask_mapping(mapping: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow-safe copy of a mapping with sensitive keys and strings masked."""
    sensitive_keys = {
        "password",
        "secret",
        "aws_secret_access_key",
        "aws_session_token",
        "token",
        "api_key",
        "private_key",
    }
    masked: dict[str, Any] = {}
    for k, v in mapping.items():
        if k.lower() in sensitive_keys:
            masked[k] = "[REDACTED]"
        elif isinstance(v, str):
            masked[k] = mask_secrets(v)
        elif isinstance(v, dict):
            masked[k] = mask_mapping(v)
        else:
            masked[k] = v
    return masked


class RedactingLogFilter(logging.Filter):
    """Logging filter that masks credentials in log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_secrets(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    mask_secrets(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = mask_mapping(record.args)
        return True


def get_logger(name: str) -> logging.Logger:
    """Return a Redwatch logger configured with secret-masking filter."""
    logger = logging.getLogger(f"redwatch.{name}")
    if not any(isinstance(f, RedactingLogFilter) for f in logger.filters):
        logger.addFilter(RedactingLogFilter())
    return logger
