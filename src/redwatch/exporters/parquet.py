"""Optional Apache Parquet exporter backed by PyArrow."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from redwatch.exceptions import OptionalDependencyError


def export_parquet(records: Sequence[Any], path: str | Path | None = None) -> bytes:
    """Serialize Pydantic models or dicts into Snappy-compressed Parquet bytes."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise OptionalDependencyError(
            "pyarrow is required for Parquet export. Install with: pip install 'redwatch[parquet]'"
        ) from exc

    normalized: list[dict[str, Any]] = []
    for item in records:
        raw = item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
        flat: dict[str, Any] = {}
        for k, v in raw.items():
            if isinstance(v, (dict, list)):
                flat[k] = json.dumps(v, default=str)
            else:
                flat[k] = v
        normalized.append(flat)

    table = pa.Table.from_pylist(normalized)
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="snappy")
    payload = buf.getvalue()
    if path is not None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(payload)
    return payload
