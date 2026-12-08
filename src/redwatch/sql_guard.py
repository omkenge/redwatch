"""Safe SQL template loader and strict read-only SQL validator."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from redwatch.errors import UnsafeSqlError

_FORBIDDEN_SQL_TOKENS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|VACUUM|ANALYZE|ANALYSE|"
    r"CANCEL|GRANT|REVOKE|COPY|UNLOAD|CALL|MERGE|EXECUTE|PREPARE|DEALLOCATE|"
    r"LOCK|SET|RESET|REINDEX|COMMENT|OWNER|INTO)\b",
    re.IGNORECASE,
)

_SQL_STRIP_RE = re.compile(
    r"(?P<line_comment>--[^\n]*)"
    r"|(?P<block_comment>/\*[\s\S]*?\*/)"
    r"|(?P<single_quote>'(?:''|\\.|[^'\\])*')"
    r"|(?P<dollar_quote>\$([A-Za-z_][A-Za-z0-9_]*)?\$[\s\S]*?\$\5\$)",
)


def _strip_comments_and_literals(sql: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        if match.group("line_comment") or match.group("block_comment"):
            return " "
        return "''"

    return _SQL_STRIP_RE.sub(_replace, sql)


def resolve_sql_dir(sql_dir: str | Path | None = None) -> Path:
    """Locate the RedWatch sql/ directory."""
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
            here.parents[2] / "sql",
            here.parents[1] / "sql",
            Path(sys.prefix) / "share" / "redwatch" / "sql",
        ]
    )

    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    raise UnsafeSqlError(
        "Unable to locate RedWatch sql/ directory. Pass sql_dir or set REDWATCH_SQL_DIR."
    )


def validate_read_only_sql(sql: str) -> None:
    """Ensure SQL statements are strictly single read-only SELECT or WITH queries."""
    cleaned = _strip_comments_and_literals(sql).strip()
    if not cleaned:
        raise UnsafeSqlError("SQL statement is empty")

    body = cleaned[:-1].strip() if cleaned.endswith(";") else cleaned
    if ";" in body:
        raise UnsafeSqlError("Blocked multi-statement SQL query")

    match = _FORBIDDEN_SQL_TOKENS.search(body)
    if match:
        raise UnsafeSqlError(f"Blocked non-read-only SQL keyword '{match.group(1)}'")

    if not re.match(r"^(?:SELECT|WITH)\b", body, re.IGNORECASE):
        raise UnsafeSqlError("SQL statement must begin with SELECT or WITH")


def load_sql(
    filename: str,
    *,
    params: dict[str, int] | None = None,
    sql_dir: str | Path | None = None,
) -> str:
    """Load a SQL file from sql/ and safely substitute positive-integer parameters."""
    rel_path = Path(filename)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        raise UnsafeSqlError(f"Invalid SQL file path traversal attempt: {filename}")
    base_dir = resolve_sql_dir(sql_dir).resolve()
    target = (base_dir / rel_path).resolve()
    if not target.is_relative_to(base_dir) or target == base_dir:
        raise UnsafeSqlError(f"Invalid SQL file path traversal attempt: {filename}")
    if not target.is_file():
        raise UnsafeSqlError(f"SQL file not found: {target}")

    template = target.read_text(encoding="utf-8")
    if params:
        safe_params: dict[str, int] = {}
        for key, value in params.items():
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise UnsafeSqlError(
                    f"SQL parameter '{key}' must be a positive integer, got {value!r}"
                )
            safe_params[key] = value
        try:
            rendered = template.format(**safe_params)
        except KeyError as exc:
            raise UnsafeSqlError(f"Missing SQL template parameter {exc} in {filename}") from exc
    else:
        rendered = template

    validate_read_only_sql(rendered)
    return rendered.strip()
