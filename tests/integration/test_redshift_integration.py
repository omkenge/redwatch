"""Optional live Redshift integration tests (skipped unless REDWATCH_RUN_INTEGRATION=1)."""

from __future__ import annotations

import os

import pytest

from redwatch import RedshiftWatch

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REDWATCH_RUN_INTEGRATION") != "1",
    reason="Set REDWATCH_RUN_INTEGRATION=1 with AWS credentials to run live Redshift tests.",
)
def test_live_redshift_observability() -> None:
    cluster_id = os.environ["REDWATCH_CLUSTER_ID"]
    database = os.environ.get("REDWATCH_DATABASE", "dev")
    db_user = os.environ.get("REDWATCH_DB_USER", "redwatch_monitor")
    region = os.environ.get("REDWATCH_REGION", "us-east-1")

    with RedshiftWatch(
        cluster_identifier=cluster_id,
        database=database,
        db_user=db_user,
        region=region,
        auth="iam",
    ) as rw:
        assert rw.test_connection() is True
        info = rw.get_cluster_info()
        assert info.target_id == cluster_id
        storage = rw.get_storage_summary()
        assert storage.table_count >= 0
