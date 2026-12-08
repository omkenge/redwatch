"""Sensitive information and SQL query-text redaction utilities."""

from __future__ import annotations

import re
from typing import Any

_CREDENTIAL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Redshift COPY/UNLOAD IAM credentials clauses (supports '' escaped quotes)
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
    # AWS access key IDs
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    # Database / service URI credentials (scheme://user:password@host)
    (re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:/\s@]+:)([^@\s]+)(@)"), r"\1[REDACTED]\3"),
    # Authorization header tokens
    (
        re.compile(
            r"(\bAuthorization\s*[:=]\s*(?:Bearer|Basic|AWS4-HMAC-SHA256)\s+)[^\s,;\"']+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    # Password assignments in SQL (CREATE/ALTER USER ... PASSWORD '...')
    (
        re.compile(r"(\bPASSWORD\s+')(?:''|\\.|[^'\\])*(')", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
    # Generic secret key=value patterns
    (
        re.compile(
            r"(\b(?:password|db_password|passphrase|secret|client_secret|token|session_token|"
            r"aws_session_token|api_key|apikey|private_key|aws_secret_access_key|"
            r"secret_access_key)\s*[=:]\s*['\"]?)[^\s'\",;]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
]

# Handle SQL doubled single quotes ('') as well as backslash escapes (\').
_STRING_LITERAL_PATTERN = re.compile(r"'(?:''|\\.|[^'\\])*'")
_DOLLAR_QUOTED_PATTERN = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$[\s\S]*?\$\1\$")


def redact_secrets(text: str) -> str:
    """Scrub credentials, AWS keys, and tokens from arbitrary text."""
    result = text
    for pattern, replacement in _CREDENTIAL_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def redact_data(value: Any) -> Any:
    """Recursively scrub secrets from strings inside nested mappings and sequences."""
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        return {k: redact_data(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_data(item) for item in value)
    return value


def redact_query_text(
    query_text: str | None,
    *,
    redact_literals: bool = True,
    max_length: int = 512,
) -> str:
    """Redact credentials and optionally string literals from SQL query text."""
    if not query_text:
        return ""
    cleaned = redact_secrets(query_text)
    if redact_literals:
        cleaned = _STRING_LITERAL_PATTERN.sub("'[REDACTED]'", cleaned)
        cleaned = _DOLLAR_QUOTED_PATTERN.sub("$$[REDACTED]$$", cleaned)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_length:
        return cleaned[: max_length - 3] + "..."
    return cleaned
