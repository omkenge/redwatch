## Summary
Describe the Amazon Redshift SDK change cleanly.

## Scope & Safety Checklist
- [ ] Exclusively Amazon Redshift Python SDK (no servers, dashboards, Lambda/Docker/IaC, or non-Redshift catalog code)
- [ ] Strict read-only SQL only (`SELECT`/`WITH` validated via `validate_read_only_sql`, no DDL/DML/maintenance execution)
- [ ] Secrets, AWS keys, and SQL string literals remain masked in logs and exceptions
- [ ] Provisioned vs Serverless capability boundaries are handled explicitly (`UnsupportedCapabilityError` or deployment-aware fallback)
- [ ] Added or updated offline unit tests (`tests/unit/`) using mocked responses
- [ ] Updated docs / README / examples where public APIs changed

## Verification
Run locally before marking ready for review:
```bash
ruff check src tests examples
mypy src
pytest
```
