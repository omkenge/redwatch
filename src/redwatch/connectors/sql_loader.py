"""Safe SQL template loader with read-only validation."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from redwatch.utils.errors import CollectorError

_FORBIDDEN_SQL_TOKENS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|VACUUM|ANALYZE|ANALYSE|"
    r"CANCEL|GRANT|REVOKE|COPY|UNLOAD|CALL|MERGE|EXECUTE|PREPARE|DEALLOCATE|"
    r"LOCK|SET|RESET|REINDEX|COMMENT|OWNER|INTO)\b",
    re.IGNORECASE,
)

# Tokenizes SQL string literals, dollar-quoted strings, line comments, and block comments
# in a single left-to-right pass so comments inside string literals cannot trick stripping.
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
    """Ensure SQL statements issued by RedWatch are strictly single read-only SELECT/WITH."""
    cleaned = _strip_comments_and_literals(sql).strip()
    if not cleaned:
        raise CollectorError("Monitoring SQL statement is empty", error_code="UNSAFE_SQL")

    # Reject multi-statement queries; allow at most a single trailing semicolon.
    body = cleaned[:-1].strip() if cleaned.endswith(";") else cleaned
    if ";" in body:
        raise CollectorError(
            "Blocked multi-statement SQL query in monitoring query",
            error_code="UNSAFE_SQL",
        )

    match = _FORBIDDEN_SQL_TOKENS.search(body)
    if match:
        raise CollectorError(
            f"Blocked non-read-only SQL keyword '{match.group(1)}' in monitoring query",
            error_code="UNSAFE_SQL",
        )

    if not re.match(r"^(?:SELECT|WITH)\b", body, re.IGNORECASE):
        raise CollectorError(
            "Monitoring SQL must begin with SELECT or WITH",
            error_code="UNSAFE_SQL",
        )


def load_sql(
    filename: str,
    *,
    params: dict[str, int] | None = None,
    sql_dir: str | Path | None = None,
) -> str:
    """Load a SQL file and safely substitute bounded integer parameters."""
    rel_path = Path(filename)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        raise CollectorError(f"Invalid SQL file path traversal attempt: {filename}")
    base_dir = resolve_sql_dir(sql_dir).resolve()
    target = (base_dir / rel_path).resolve()
    if not target.is_relative_to(base_dir) or target == base_dir:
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
