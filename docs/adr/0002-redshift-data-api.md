# ADR-0002: Redshift Data API & SQL Compatibility

- **Status**: Accepted
- **Date**: 2026-12-08

## Context

Organizations run both Amazon Redshift Provisioned clusters and Redshift Serverless workgroups, often in private VPCs. Requiring direct TCP port 5439 access from AWS Lambda forces VPC attachment, NAT Gateways, or VPC endpoints, and complicates packaging native C extensions (`psycopg2`).

## Decision

1. Use the **AWS Redshift Data API** (`redshift-data` boto3 client) as the default connector (`ProvisionedRedshiftConnector` and `ServerlessRedshiftConnector`).
2. Handle asynchronous statement lifecycle explicitly: `execute_statement` -> exponential-backoff polling via `describe_statement` -> paginated `get_statement_result`, with retry/jitter on throttling (`ThrottlingException`, `LimitExceededException`) and configurable execution timeouts.
3. Maintain a **Capability Registry** (`redwatch.connectors.capabilities`) mapping each collector's SQL file to deployment-type-aware variants (`provisioned` vs `serverless`, `SYS_*` views preferred, `SVV_*`/`STV_*` where needed).
4. Clarify in documentation that Data API reaches the Redshift control/data-API endpoint over HTTPS (or AWS PrivateLink for `redshift-data`), which differs from direct VPC JDBC/ODBC routing.

## Consequences

- **Positive**: Pure-Python Lambda deployment, IAM-based temporary auth without managing DB passwords by default, works cleanly across Provisioned and Serverless.
- **Negative**: Data API enforces a 100 MB result limit and 24-hour statement retention, and adds ~0.5–2s polling latency per query. This is well-suited for periodic monitoring queries (top 30 / aggregated metrics) and avoids overloading Redshift.
