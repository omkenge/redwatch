"""SQL builders for step-level query execution details and text."""

from __future__ import annotations


def build_query_detail_sql(*, query_id: int, limit: int = 200) -> str:
    """Build explicit-column SQL against SYS_QUERY_DETAIL for a query_id."""
    return (
        "SELECT "
        "query_id, step_name, segment_id, step_id, "
        "ROUND(COALESCE(duration, 0) / 1000000.0, 4) AS duration_seconds, "
        "COALESCE(input_bytes, 0) AS input_bytes, "
        "COALESCE(output_bytes, 0) AS output_bytes, "
        "COALESCE(rows, 0) AS output_rows, "
        "COALESCE(blocks_read, 0) AS blocks_read, "
        "COALESCE(blocks_write, 0) AS blocks_write, "
        "COALESCE(spilled_block_local_disk, 0) AS spilled_local_blocks, "
        "COALESCE(spilled_block_remote_disk, 0) AS spilled_remote_blocks, "
        "CASE WHEN is_diskbased THEN 1 ELSE 0 END AS is_disk_based "
        "FROM sys_query_detail "
        f"WHERE query_id = {int(query_id)} "
        "ORDER BY duration DESC "
        f"LIMIT {max(1, int(limit))}"
    )


def build_svl_query_summary_sql(*, query_id: int, limit: int = 200) -> str:
    """Fallback SQL against Provisioned SVL_QUERY_SUMMARY."""
    return (
        "SELECT "
        "query AS query_id, label AS step_name, seg AS segment_id, step AS step_id, "
        "ROUND(COALESCE(maxtime, 0) / 1000000.0, 4) AS duration_seconds, "
        "COALESCE(bytes, 0) AS input_bytes, "
        "COALESCE(rows, 0) AS output_rows, "
        "CASE WHEN is_diskbased = 't' THEN 1 ELSE 0 END AS is_disk_based, "
        "COALESCE(workmem, 0) AS workmem_bytes "
        "FROM svl_query_summary "
        f"WHERE query = {int(query_id)} "
        "ORDER BY maxtime DESC "
        f"LIMIT {max(1, int(limit))}"
    )


def build_sys_query_text_sql(*, query_id: int) -> str:
    """Retrieve full query text chunks from SYS_QUERY_TEXT when available."""
    return (
        "SELECT query_id, sequence, text "
        "FROM sys_query_text "
        f"WHERE query_id = {int(query_id)} "
        "ORDER BY sequence ASC "
        "LIMIT 200"
    )
