"""Optional pandas DataFrame exporter."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from redwatch.core.models import Finding
from redwatch.exceptions import OptionalDependencyError


def to_dataframe(records: Sequence[Any]) -> Any:
    """Convert any sequence of Pydantic models or dicts into a pandas DataFrame."""
    try:
        import pandas as pd
    except ImportError as exc:
        raise OptionalDependencyError(
            "pandas is required for DataFrame conversion. "
            "Install with: pip install 'redwatch[pandas]'"
        ) from exc

    rows = [r.model_dump(mode="json") if hasattr(r, "model_dump") else dict(r) for r in records]
    return pd.DataFrame(rows)


def findings_to_dataframe(findings: Sequence[Finding]) -> Any:
    """Convert Redwatch Findings into a pandas DataFrame."""
    return to_dataframe(findings)
