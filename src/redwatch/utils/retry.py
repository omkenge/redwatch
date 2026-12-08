"""Exponential backoff with jitter retry utility."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class RetryPolicy:
    """Configuration for exponential backoff with full jitter."""

    max_attempts: int = 4
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 16.0
    jitter: bool = True


def compute_backoff_delay(attempt: int, policy: RetryPolicy) -> float:
    """Compute delay in seconds for a 1-based retry attempt."""
    raw = min(policy.max_delay_seconds, policy.base_delay_seconds * (2 ** max(0, attempt - 1)))
    if not policy.jitter:
        return float(raw)
    return random.uniform(0.0, float(raw))  # noqa: S311


def retry_call[T](
    fn: Callable[[], T],
    *,
    is_retryable: Callable[[Exception], bool],
    policy: RetryPolicy | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    on_retry: Callable[[int, Exception, float], None] | None = None,
) -> T:
    """Execute ``fn`` with exponential backoff on retryable exceptions."""
    cfg = policy or RetryPolicy()
    if cfg.max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")

    last_exc: Exception | None = None
    for attempt in range(1, cfg.max_attempts + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt >= cfg.max_attempts or not is_retryable(exc):
                raise
            delay = compute_backoff_delay(attempt, cfg)
            if on_retry is not None:
                on_retry(attempt, exc, delay)
            if delay > 0:
                sleep_fn(delay)

    assert last_exc is not None
    raise last_exc
