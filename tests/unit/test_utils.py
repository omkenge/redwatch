"""Unit tests for RedWatch utilities (errors, logging, redaction, retry)."""

from __future__ import annotations

import json
import logging

import pytest

from redwatch.utils.errors import ConfigurationError, ThrottlingError
from redwatch.utils.logging import JsonFormatter, set_correlation_id
from redwatch.utils.redaction import redact_query_text, redact_secrets
from redwatch.utils.retry import RetryPolicy, retry_call


def test_redact_secrets_scrubs_credentials_and_keys() -> None:
    sql = (
        "COPY sales FROM 's3://bucket/data' "
        "CREDENTIALS 'aws_access_key_id=AKIAIOSFODNN7EXAMPLE;"
        "aws_secret_access_key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY';"
    )
    scrubbed = redact_secrets(sql)
    assert "AKIAIOSFODNN7EXAMPLE" not in scrubbed
    assert "wJalrXUtnFEMI" not in scrubbed
    assert "[REDACTED]" in scrubbed


def test_redact_query_text_redacts_literals_and_truncates() -> None:
    sql = "SELECT * FROM users WHERE email = 'alice@example.com' AND token = 'secret123'"
    cleaned = redact_query_text(sql, redact_literals=True, max_length=60)
    assert "alice@example.com" not in cleaned
    assert "secret123" not in cleaned
    assert len(cleaned) <= 60


def test_json_formatter_includes_correlation_id_and_redacts() -> None:
    set_correlation_id("corr-test-123")
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="redwatch.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Found key AKIAIOSFODNN7EXAMPLE",
        args=(),
        exc_info=None,
    )
    payload = json.loads(formatter.format(record))
    assert payload["correlation_id"] == "corr-test-123"
    assert "AKIAIOSFODNN7EXAMPLE" not in payload["message"]
    assert payload["level"] == "INFO"


def test_retry_call_retries_until_success() -> None:
    attempts = 0
    sleeps: list[float] = []

    def flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise ThrottlingError("rate exceeded")
        return "ok"

    result = retry_call(
        flaky,
        is_retryable=lambda exc: isinstance(exc, ThrottlingError),
        policy=RetryPolicy(max_attempts=4, base_delay_seconds=0.1, jitter=False),
        sleep_fn=sleeps.append,
    )
    assert result == "ok"
    assert attempts == 3
    assert sleeps == [0.1, 0.2]


def test_retry_call_stops_on_non_retryable() -> None:
    with pytest.raises(ConfigurationError):
        retry_call(
            lambda: (_ for _ in ()).throw(ConfigurationError("bad config")),
            is_retryable=lambda exc: isinstance(exc, ThrottlingError),
            policy=RetryPolicy(max_attempts=3),
            sleep_fn=lambda _: None,
        )
