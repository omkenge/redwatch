# Architecture & Performance Considerations

## Layers

1. **Connection & Guardrails (`redwatch.core.connection`, `redwatch.sql.guard`)**: Async Redshift Data API polling with backoff retries, optional direct `psycopg` read-only connections, TTL caching, and strict single-statement `SELECT`/`WITH` validation.
2. **SQL Builders (`redwatch.sql`)**: Time-bounded queries (`DATEADD(hour, -N, GETDATE())`), `LIMIT` bounds, and explicit column lists (never `SELECT *`).
3. **Collectors (`redwatch.collectors`)**: Cluster, Query, Table, Storage, and Workload collectors decoupled from analysis.
4. **Intelligence & Analysis (`redwatch.intelligence`, `redwatch.analysis`)**: 12 deterministic rules, custom rule registration, explainable `HealthScore`, and evidence-backed `RootCauseHypothesis` correlation.
5. **History & Exporters (`redwatch.history`, `redwatch.exporters`)**: Optional `memory://`, `sqlite:///`, and `postgresql://` stores plus JSON, Pandas, and Parquet exporters.
