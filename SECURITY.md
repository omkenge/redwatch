# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| 1.0.x | Yes |

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.
Report security issues privately via GitHub Security Advisories or contact the maintainers directly with:

- Affected component or template
- Steps to reproduce
- Potential impact and suggested remediation

## Security Design Principles in RedWatch

- **Read-only monitoring**: Destructive SQL keywords are rejected before execution.
- **No stored secrets**: Passwords and AWS access keys are rejected by the YAML loader; use IAM temporary credentials or AWS Secrets Manager ARNs.
- **Query redaction**: String literals and `CREDENTIALS` clauses are redacted in logs and metadata.
- **Private infrastructure**: S3 buckets enforce `PublicAccessBlock`, SSE-S3/KMS encryption, and TLS-only bucket policies.
