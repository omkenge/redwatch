# Docker Deployment

Run RedWatch locally or on ECS/EKS/EC2 using the official `Dockerfile` and `docker-compose.yaml`. The container executes the exact same `redwatch` monitoring engine (`redwatch run --loop`).

## Quick Start

1. Copy `.env.example` to `.env` and fill in your target Redshift cluster or serverless workgroup (never put raw passwords or AWS access keys in `.env` when using IAM roles or mounted `~/.aws` profiles).
2. Build and run with Docker Compose:

```bash
docker compose up --build -d
```

3. Or run standalone:

```bash
docker build -t redwatch:1.0.0 .
docker run --rm --env-file .env \
  -v ~/.aws:/home/redwatch/.aws:ro \
  -p 9108:9108 \
  redwatch:1.0.0 run --loop --interval 300
```

## Prometheus Metrics Endpoint

When `REDWATCH_PROMETHEUS_ENABLED=true`, RedWatch exposes metrics on port `9108` (`http://localhost:9108/metrics`). You can import `dashboards/grafana-redshift-dashboard.json` into Grafana to visualize them.

## Graceful Shutdown & Healthcheck

- The container runs as non-root UID `10001`.
- `SIGINT` and `SIGTERM` finish the active cycle cleanly before exiting.
- `HEALTHCHECK` validates Python package and configuration loading.
