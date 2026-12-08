# Security & IAM Architecture

## Core Security Controls

1. **Read-Only Redshift Queries**: `redwatch.connectors.sql_loader.validate_read_only_sql` blocks `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `CREATE`, `VACUUM`, `ANALYZE`, `CANCEL`, `GRANT`, and `REVOKE`.
2. **No Stored Secrets**: `redwatch.config.loader` explicitly rejects `password`, `aws_access_key_id`, and `aws_secret_access_key` keys in YAML. Use IAM auth (`DbUser` / workgroup credentials) or `secret_arn`.
3. **Query & Log Redaction**: `redwatch.utils.redaction` strips AWS access keys (`AKIA...`/`ASIA...`), `CREDENTIALS '...'` clauses, `PASSWORD '...'`, and string literals in SQL query text before exporting to CloudWatch Logs or S3.
4. **Encrypted, Private Storage**: S3 buckets created by RedWatch enforce `PublicAccessBlockConfiguration` (all 4 flags `true`), SSE-S3 AES-256 (or KMS), and TLS-only bucket policies (`aws:SecureTransport = false` denied). CloudWatch Log Groups enforce configurable retention (`RetentionInDays`).

## Redshift Database Setup (Least Privilege)

Create a dedicated read-only monitoring user inside Redshift:

```sql
CREATE USER redwatch_monitor PASSWORD DISABLE;
GRANT ROLE sys:monitor TO redwatch_monitor;
GRANT SELECT ON svv_table_info TO redwatch_monitor;
```

## IAM Policies

See [infrastructure/policies/README.md](../infrastructure/policies/README.md) for a permission-by-permission breakdown of:
- `infrastructure/policies/deployment-policy.json` (used once by `redwatch deploy`)
- `infrastructure/policies/runtime-policy.json` (used by Lambda/Docker at runtime)
