# Security Policy

- **Read-Only Default**: `RedshiftWatch(..., read_only=True)` blocks non-`SELECT`/`WITH` statements, multi-statement SQL, and maintenance commands.
- **No Credential Leakage**: Passwords (`SecretStr`), AWS keys, URIs, and SQL string literals are masked by `redwatch.redaction` before logging or returning query strings.
- Report security issues privately via GitHub Security Advisories rather than public issues.
