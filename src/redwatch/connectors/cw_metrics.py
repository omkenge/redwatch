"""Read-only CloudWatch metrics reader for AWS/Redshift and AWS/Redshift-Serverless."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from redwatch.core.interfaces import CloudWatchMetricsReader
from redwatch.utils.errors import ConnectorError, InsufficientPermissionsError, ThrottlingError
from redwatch.utils.retry import RetryPolicy, retry_call


class BotoCloudWatchMetricsReader(CloudWatchMetricsReader):
    """Reads AWS-vended Redshift metrics from Amazon CloudWatch."""

    def __init__(
        self,
        *,
        region: str,
        client: Any | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self._client = client or boto3.client("cloudwatch", region_name=region)
        self._retry_policy = retry_policy or RetryPolicy()

    def get_metric_statistics(
        self,
        *,
        namespace: str,
        metric_name: str,
        dimensions: list[dict[str, str]],
        period_seconds: int,
        lookback_minutes: int,
        statistic: str = "Average",
    ) -> list[dict[str, Any]]:
        end_time = datetime.now(UTC)
        start_time = end_time - timedelta(minutes=lookback_minutes)

        def _invoke() -> dict[str, Any]:
            try:
                resp: dict[str, Any] = self._client.get_metric_statistics(
                    Namespace=namespace,
                    MetricName=metric_name,
                    Dimensions=dimensions,
                    StartTime=start_time,
                    EndTime=end_time,
                    Period=period_seconds,
                    Statistics=[statistic],
                )
                return resp
            except ClientError as exc:
                code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
                msg = str(exc.response.get("Error", {}).get("Message", str(exc)))
                if code in {"Throttling", "ThrottlingException"}:
                    raise ThrottlingError(f"CloudWatch throttling: {msg}") from exc
                if code in {"AccessDenied", "AccessDeniedException"}:
                    raise InsufficientPermissionsError(f"CloudWatch access denied: {msg}") from exc
                raise ConnectorError(f"CloudWatch get_metric_statistics failed: {msg}") from exc
            except BotoCoreError as exc:
                raise ConnectorError(f"CloudWatch transport error: {exc}") from exc

        resp = retry_call(
            _invoke,
            is_retryable=lambda exc: isinstance(exc, ThrottlingError),
            policy=self._retry_policy,
        )
        datapoints: list[dict[str, Any]] = list(resp.get("Datapoints", []))
        datapoints.sort(key=lambda dp: dp.get("Timestamp", datetime.min.replace(tzinfo=UTC)))
        return datapoints
