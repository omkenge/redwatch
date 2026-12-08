"""Example: Inspect active Redshift sessions, locks, and blocking chains."""

from redwatch import RedshiftWatch

with RedshiftWatch(
    cluster_identifier="production-cluster",
    database="analytics",
    db_user="redwatch_monitor",
    region="ap-south-1",
) as rw:
    sessions = rw.sessions.active(limit=50)
    print(f"Active sessions: {len(sessions)}")

    waiting_locks = rw.sessions.locks(blocking_only=True, limit=50)
    print(f"Waiting locks: {len(waiting_locks)}")

    blocking_report = rw.sessions.blocking_chains()
    print(blocking_report.summary)
    for chain in blocking_report.chains:
        print(f"  {chain.summary}")
