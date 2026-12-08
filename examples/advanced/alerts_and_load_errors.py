"""Example: Inspect planner alert events, COPY load errors, and read-only maintenance plan."""

from redwatch import RedshiftWatch

with RedshiftWatch(
    cluster_identifier="production-cluster",
    database="analytics",
    db_user="redwatch_monitor",
    region="ap-south-1",
) as rw:
    alerts = rw.diagnostics.alerts(hours=24, limit=25)
    print(f"Recent alert events: {len(alerts)}")

    load_errors = rw.diagnostics.load_errors(hours=24, limit=25)
    for err in load_errors:
        print(f"  query={err.query_id} file={err.filename}:{err.line_number} -> {err.err_reason}")

    plan = rw.diagnostics.maintenance_plan(schema="public")
    print(plan.summary)
    for action in plan.actions:
        print(f"  [{action.priority.upper()}] {action.suggested_sql} -- {action.reason}")
