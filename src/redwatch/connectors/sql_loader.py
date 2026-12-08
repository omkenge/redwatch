"""Safe SQL template loader with read-only validation."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from redwatch.utils.errors import CollectorError

_FORBIDDEN_SQL_TOKENS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|VACUUM|ANALYZE|CANCEL|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


def resolve_sql_dir(sql_dir: str | Path | None = None) -> Path:
    """Locate the RedWatch sql/ directory across editable, wheel, Lambda, and Docker layouts."""
    candidates: list[Path] = []
    if sql_dir is not None:
        candidates.append(Path(sql_dir))
    env_dir = os.environ.get("REDWATCH_SQL_DIR")
    if env_dir:
        candidates.append(Path(env_dir))

    here = Path(__file__).resolve()
    candidates.extend(
        [
            Path.cwd() / "sql",
            here.parents[3] / "sql",  # <repo>/sql when running from src/redwatch/connectors/
            here.parents[1] / "sql",  # fallback if bundled inside package
            Path("/var/task/sql"),
            Path("/app/sql"),
            Path(sys.prefix) / "share" / "redwatch" / "sql",
        ]
    )

    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    raise CollectorError(
        "Unable to locate RedWatch SQL directory. Set REDWATCH_SQL_DIR or run from project root."
    )


def validate_read_only_sql(sql: str) -> None:
    """Ensure SQL statements issued by RedWatch are strictly read-only."""
    # Strip SQL comments before checking keywords
    no_comments = re.sub(r"--.*?$", "", sql, flags=re.MULTILINE)
    no_comments = re.sub(r"/\*.*?\*/", "", no_comments, flags=re.DOTALL)
    match = _FORBIDDEN_SQL_TOKENS.search(no_comments)
    if match:
        raise CollectorError(
            f"Blocked non-read-only SQL keyword '{match.group(1)}' in monitoring query",
            error_code="UNSAFE_SQL",
        )


def load_sql(
    filename: str,
    *,
    params: dict[str, int] | None = None,
    sql_dir: str | Path | None = None,
) -> str:
    """Load a SQL file and safely substitute bounded integer parameters."""
    base_dir = resolve_sql_dir(sql_dir)
    target = (base_dir / filename).resolve()
    if base_dir.resolve() not in target.parents:
        raise CollectorError(f"Invalid SQL file path traversal attempt: {filename}")
    if not target.is_file():
        raise CollectorError(f"SQL file not found: {target}")

    template = target.read_text(encoding="utf-8")
    if params:
        safe_params: dict[str, int] = {}
        for key, value in params.items():
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise CollectorError(
                    f"SQL parameter '{key}' must be a positive integer, got {value!r}"
                )
            safe_params[key] = value
        try:
            rendered = template.format(**safe_params)
        except KeyError as exc:
            raise CollectorError(f"Missing SQL template parameter {exc} in {filename}") from exc
    else:
        rendered = template

    validate_read_only_sql(rendered)
    return rendered.strip()
