"""Deep single-query performance diagnosis example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    ) as rw:
        slow = rw.get_slow_queries(hours=24, threshold_seconds=60.0, limit=5)
        for q in slow:
            analysis = rw.analyze_query(q.query_id, include_explain=False)
            print(analysis.summary)
            print("Issues:", [f.rule_id for f in analysis.performance_issues])
            print("Recommendations:", analysis.recommendations)
