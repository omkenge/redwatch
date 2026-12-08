# ADR-0001: Core Engine & Plugin Architecture

- **Status**: Accepted
- **Date**: 2026-12-08

## Context

RedWatch must support five deployment modes (CLI, CloudFormation Lambda, S3 release bundle, Docker, Terraform) without duplicating monitoring, SQL execution, processing, or export logic.

## Decision

1. Implement a single Python package (`redwatch`) following clean architecture with explicit interfaces (`BaseCollector`, `BaseExporter`, `RedshiftConnector`).
2. Use registry patterns (`CollectorRegistry`, `ExporterRegistry`) so new collectors and exporters can be registered without altering `MonitoringEngine`.
3. Inject AWS SDK clients (`boto3` clients for `redshift-data`, `cloudwatch`, `logs`, `s3`, `sts`, `redshift`, `redshift-serverless`, `cloudformation`) at the entrypoints (`cli` and `lambda/handler.py`) rather than instantiating globals inside collectors or exporters.

## Consequences

- **Positive**: 100% unit-testable without a live AWS account using dependency-injected fakes/mocks; zero divergence between Lambda, Docker, and CLI behavior.
- **Negative**: Slightly more boilerplate at composition roots (`build_engine()`), which is encapsulated in a single factory helper.
