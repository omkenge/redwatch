"""Read-only Redshift system-view SQL builders and safety guardrails."""

from redwatch.sql.diagnostics import (
    build_alert_events_sql,
    build_external_tables_sql,
    build_list_databases_sql,
    build_list_schemas_sql,
    build_load_errors_sql,
)
from redwatch.sql.guard import (
    fingerprint_sql,
    normalize_sql,
    quote_literal,
    validate_identifier,
    validate_read_only_sql,
)
from redwatch.sql.query_details import (
    build_query_detail_sql,
    build_svl_query_summary_sql,
    build_sys_query_text_sql,
)
from redwatch.sql.query_history import (
    build_expensive_queries_sql,
    build_inflight_provisioned_sql,
    build_running_queries_sql,
    build_sys_query_history_sql,
)
from redwatch.sql.sessions import (
    build_active_sessions_sql,
    build_locks_sql,
    build_user_workload_sql,
)
from redwatch.sql.storage import build_storage_tables_sql
from redwatch.sql.table_stats import (
    build_list_tables_sql,
    build_slice_diskusage_sql,
    build_table_columns_sql,
    build_table_info_sql,
)
from redwatch.sql.workload import (
    build_provisioned_wlm_queue_sql,
    build_serverless_workload_breakdown_sql,
    build_workload_summary_sql,
)

__all__ = [
    "build_active_sessions_sql",
    "build_alert_events_sql",
    "build_expensive_queries_sql",
    "build_external_tables_sql",
    "build_inflight_provisioned_sql",
    "build_list_databases_sql",
    "build_list_schemas_sql",
    "build_list_tables_sql",
    "build_load_errors_sql",
    "build_locks_sql",
    "build_provisioned_wlm_queue_sql",
    "build_query_detail_sql",
    "build_running_queries_sql",
    "build_serverless_workload_breakdown_sql",
    "build_slice_diskusage_sql",
    "build_storage_tables_sql",
    "build_svl_query_summary_sql",
    "build_sys_query_history_sql",
    "build_sys_query_text_sql",
    "build_table_columns_sql",
    "build_table_info_sql",
    "build_user_workload_sql",
    "build_workload_summary_sql",
    "fingerprint_sql",
    "normalize_sql",
    "quote_literal",
    "validate_identifier",
    "validate_read_only_sql",
]
