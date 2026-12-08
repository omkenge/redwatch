"""Sensitive information and SQL query-text redaction utilities."""

from __future__ import annotations

import re

_CREDENTIAL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Redshift COPY/UNLOAD IAM credentials clauses
    (
        re.compile(r"(CREDENTIALS\s+['\"]).*?(['\"])", re.IGNORECASE | re.DOTALL),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(r"(ACCESS_KEY_ID\s+['\"]).*?(['\"])", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(r"(SECRET_ACCESS_KEY\s+['\"]).*?(['\"])", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(r"(SESSION_TOKEN\s+['\"]).*?(['\"])", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
    # AWS access key IDs
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    # Password assignments in SQL (CREATE/ALTER USER ... PASSWORD '...')
    (
        re.compile(r"(\bPASSWORD\s+['\"]).*?(['\"])", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
    # Generic secret key=value patterns
    (
        re.compile(
            r"(\b(?:password|secret|token|api_key|apikey|aws_secret_access_key)\s*[=:]\s*['\"]?)"
            r"[^\s'\",;]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
]

_STRING_LITERAL_PATTERN = re.compile(r"'([^'\\]|\\.)*'")


def redact_secrets(text: str) -> str:
    """Scrub credentials, AWS keys, and tokens from arbitrary text."""
    result = text
    for pattern, replacement in _CREDENTIAL_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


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
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_length:
        return cleaned[: max_length - 3] + "..."
    return cleaned
