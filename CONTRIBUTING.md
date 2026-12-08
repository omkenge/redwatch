# Contributing to Redwatch

1. Install in editable dev mode:
   ```bash
   pip install -e ".[dev,parquet]"
   ```
2. Run quality checks before submitting a PR:
   ```bash
   ruff check src tests examples
   mypy src
   pytest
   ```
3. Follow strict read-only guarantees: never issue DDL, DML, or automatic maintenance SQL (`VACUUM`, `ANALYZE`, `CANCEL`), never fabricate unsupported metrics, and always mask credentials in logs and errors.
