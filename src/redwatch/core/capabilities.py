"""Deployment-aware and permission-aware Redshift capability detection."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from redwatch.config import DeploymentType, TransportMode
from redwatch.core.base import QueryExecutor
from redwatch.exceptions import PermissionError, QueryExecutionError


class CapabilityStatus(str, Enum):
    """Support status of a Redshift system view or AWS metric."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    PERMISSION_DENIED = "permission_denied"
    UNKNOWN = "unknown"


class ViewCapability(BaseModel):
    """Capability descriptor for a Redshift system view or API source."""

    source: str
    status: CapabilityStatus
    reason: str = ""


class RedshiftCapabilities(BaseModel):
    """Resolved deployment and permission capabilities for the active target."""

    deployment_type: DeploymentType
    transport: TransportMode
    views: dict[str, ViewCapability] = Field(default_factory=dict)
    cloudwatch_available: bool = False

    def is_supported(self, source: str) -> bool:
        cap = self.views.get(source.lower())
        return cap is not None and cap.status == CapabilityStatus.SUPPORTED


_PROVISIONED_ONLY_VIEWS = frozenset(
    {
        "svl_query_summary",
        "svl_query_report",
        "stv_inflight",
        "stv_recents",
        "stv_locks",
        "stv_sessions",
        "svv_transactions",
        "stl_query",
        "stl_wlm_query",
        "stl_alert_event_log",
        "stl_load_errors",
        "svv_diskusage",
    }
)

_UNIFIED_VIEWS = (
    "sys_query_history",
    "sys_query_detail",
    "sys_query_text",
    "sys_session_history",
    "sys_transaction_history",
    "sys_load_error_detail",
    "svv_table_info",
    "svv_tables",
    "svv_columns",
    "svv_databases",
    "svv_schemata",
    "svv_external_tables",
)

_ALL_VIEWS = (*_UNIFIED_VIEWS, *sorted(_PROVISIONED_ONLY_VIEWS))


def probe_capabilities(
    connection: QueryExecutor,
    deployment_type: DeploymentType,
    transport: TransportMode,
    *,
    probe_permissions: bool = False,
    cloudwatch_available: bool = False,
) -> RedshiftCapabilities:
    """Determine supported Redshift views based on deployment type and optional live probes."""
    views: dict[str, ViewCapability] = {}
    for view in _ALL_VIEWS:
        if deployment_type == DeploymentType.SERVERLESS and view in _PROVISIONED_ONLY_VIEWS:
            views[view] = ViewCapability(
                source=view,
                status=CapabilityStatus.UNSUPPORTED,
                reason=f"{view} is only available on Redshift Provisioned clusters",
            )
            continue

        if not probe_permissions:
            views[view] = ViewCapability(
                source=view,
                status=CapabilityStatus.SUPPORTED,
                reason="Supported for deployment type (not probed live)",
            )
            continue

        try:
            connection.execute_read_only(f"SELECT 1 FROM {view} LIMIT 1")
            views[view] = ViewCapability(source=view, status=CapabilityStatus.SUPPORTED)
        except PermissionError as exc:
            views[view] = ViewCapability(
                source=view,
                status=CapabilityStatus.PERMISSION_DENIED,
                reason=str(exc),
            )
        except QueryExecutionError as exc:
            views[view] = ViewCapability(
                source=view,
                status=CapabilityStatus.UNSUPPORTED,
                reason=str(exc),
            )

    return RedshiftCapabilities(
        deployment_type=deployment_type,
        transport=transport,
        views=views,
        cloudwatch_available=cloudwatch_available,
    )
