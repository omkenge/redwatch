"""JSON report exporter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def export_json(data: Any, path: str | Path | None = None, *, indent: int = 2) -> str:
    """Serialize a Redwatch report or list of Pydantic models to JSON."""
    payload: Any
    if hasattr(data, "model_dump"):
        payload = data.model_dump(mode="json")
    elif isinstance(data, list):
        payload = [
            item.model_dump(mode="json") if hasattr(item, "model_dump") else item
            for item in data
        ]
    else:
        payload = data
    rendered = json.dumps(payload, indent=indent, default=str)
    if path is not None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered + "\n", encoding="utf-8")
    return rendered
