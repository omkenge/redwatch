"""Strict read-only SQL guardrails and safe SQL identifier quoting."""

from __future__ import annotations

import hashlib
import re

from redwatch.exceptions import ReadOnlyViolationError

_FORBIDDEN_SQL_RE = re.compile(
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

_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,127}$")
_NUM_LITERAL_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
_IN_LIST_RE = re.compile(r"\bIN\s*\(\s*\?(?:\s*,\s*\?)+\s*\)", re.IGNORECASE)


def _strip_comments_and_literals(sql: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        if match.group("line_comment") or match.group("block_comment"):
            return " "
        return "''"

    return _SQL_STRIP_RE.sub(_replace, sql)


def validate_read_only_sql(sql: str, *, allow_explain: bool = False) -> None:
    """Validate that SQL is a single read-only SELECT, WITH, or optional EXPLAIN statement."""
    cleaned = _strip_comments_and_literals(sql).strip()
    if not cleaned:
        raise ReadOnlyViolationError("SQL statement is empty")

    body = cleaned[:-1].strip() if cleaned.endswith(";") else cleaned
    if ";" in body:
        raise ReadOnlyViolationError("Multi-statement SQL queries are blocked")

    match = _FORBIDDEN_SQL_RE.search(body)
    if match:
        raise ReadOnlyViolationError(f"Blocked non-read-only SQL keyword '{match.group(1)}'")

    allowed_prefix = (
        r"^(?:SELECT|WITH|EXPLAIN\s+(?:SELECT|WITH))\b"
        if allow_explain
        else r"^(?:SELECT|WITH)\b"
    )
    if not re.match(allowed_prefix, body, re.IGNORECASE):
        raise ReadOnlyViolationError("Only single read-only SELECT/WITH queries are permitted")


def validate_identifier(name: str, *, kind: str = "identifier") -> str:
    """Validate a Redshift schema, table, or column identifier to prevent SQL injection."""
    cleaned = name.strip()
    if not _SAFE_IDENT_RE.match(cleaned):
        raise ReadOnlyViolationError(f"Unsafe SQL {kind}: {name!r}")
    return cleaned


def quote_literal(value: str) -> str:
    """Safely single-quote a string literal for Redshift system-view filter clauses."""
    return "'" + value.replace("'", "''") + "'"


def normalize_sql(sql: str) -> str:
    """Normalize SQL into a parameter-free template by masking comments, literals, and IN-lists."""
    def _replace(match: re.Match[str]) -> str:
        if match.group("line_comment") or match.group("block_comment"):
            return " "
        return "?"

    stripped = _SQL_STRIP_RE.sub(_replace, sql)
    no_nums = _NUM_LITERAL_RE.sub("?", stripped)
    collapsed_in = _IN_LIST_RE.sub("in (?)", no_nums)
    return re.sub(r"\s+", " ", collapsed_in).strip().lower()


def fingerprint_sql(sql: str) -> str:
    """Return a deterministic 16-char SHA-256 hash of a normalized SQL template."""
    normalized = normalize_sql(sql)
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
