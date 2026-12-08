# Security Policy

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.
Report security issues privately via GitHub Security Advisories with affected component, steps to reproduce, and potential impact.

## Security Guarantees in RedWatch

- **Read-only SQL enforcement**: `redwatch.sql_guard.validate_read_only_sql` enforces single `SELECT` or `WITH` statements and blocks writes, DDL, `COPY`, `UNLOAD`, `CALL`, `SELECT ... INTO`, and multi-statement queries.
- **No stored passwords**: `RedshiftTarget` uses AWS IAM temporary credentials or an AWS Secrets Manager ARN.
- **Secret & literal redaction**: `redwatch.redaction` scrubs AWS access keys, connection URIs, bearer tokens, `CREDENTIALS` clauses, and SQL string literals (including `''` escaped quotes and dollar-quoted strings).
