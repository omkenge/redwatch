"""Unit tests for CloudWatch/Grafana dashboards and CloudWatch Alarm specifications."""

from __future__ import annotations

import json

from redwatch.alerts import build_alarm_specs
from redwatch.config import build_default_config
from redwatch.dashboard import (
    build_cloudwatch_dashboard,
    build_grafana_dashboard,
    render_cloudwatch_dashboard_json,
    render_grafana_dashboard_json,
)
from redwatch.types import RedshiftDeploymentType


def test_cloudwatch_dashboard_renders_all_sections_and_disabled_placeholder() -> None:
    cfg = build_default_config(region="ap-south-1", target_id="prod-rs", db_user="monitor")
    body = build_cloudwatch_dashboard(cfg)
    assert len(body["widgets"]) >= 12
    rendered = render_cloudwatch_dashboard_json(cfg)
    parsed = json.loads(rendered)
    assert "widgets" in parsed

    # Disable storage and query_performance and verify explicit unavailable text widgets
    cfg.collectors.storage.enabled = False
    cfg.collectors.query_performance.enabled = False
    disabled_body = build_cloudwatch_dashboard(cfg)
    text_widgets = [w for w in disabled_body["widgets"] if w["type"] == "text"]
    joined = "\n".join(w["properties"]["markdown"] for w in text_widgets)
    assert "Collector `storage` is disabled" in joined
    assert "Collector `query_performance` is disabled" in joined


def test_serverless_dashboard_and_grafana_dashboard() -> None:
    cfg = build_default_config(
        region="us-east-1",
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        target_id="analytics-wg",
    )
    cw_body = build_cloudwatch_dashboard(cfg)
    assert any(
        "ComputeCapacity" in json.dumps(w)
        for w in cw_body["widgets"]
    )
    gf_body = build_grafana_dashboard(cfg)
    assert gf_body["uid"] == "redwatch-redshift-360"
    assert len(gf_body["panels"]) == 9
    assert json.loads(render_grafana_dashboard_json(cfg))["title"] == "RedWatch-Redshift-360"


def test_alarm_specs_generation() -> None:
    cfg = build_default_config(region="us-east-1", target_id="prod-rs", db_user="monitor")
    specs = build_alarm_specs(cfg)
    names = {s.alarm_name for s in specs}
    assert any(n.endswith("-high-cpu") for n in names)
    assert any(n.endswith("-high-storage") for n in names)
    assert any(n.endswith("-slow-queries") for n in names)
    assert any(n.endswith("-collector-health") for n in names)

    topic = "arn:aws:sns:us-east-1:123456789012:t"
    kwargs = specs[0].to_put_metric_alarm_kwargs(sns_topic_arn=topic)
    assert kwargs["AlarmActions"] == [topic]
