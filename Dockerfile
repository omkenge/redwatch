FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    REDWATCH_SQL_DIR=/app/sql

WORKDIR /app

# Create non-root runtime user
RUN groupadd --gid 10001 redwatch && \
    useradd --uid 10001 --gid 10001 --shell /sbin/nologin --create-home redwatch

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY sql ./sql
COPY dashboards ./dashboards
COPY redwatch.example.yaml ./redwatch.example.yaml
COPY deployment/docker/entrypoint.sh /usr/local/bin/redwatch-entrypoint

RUN pip install --upgrade pip && \
    pip install ".[all]" && \
    chmod +x /usr/local/bin/redwatch-entrypoint && \
    chown -R redwatch:redwatch /app

USER 10001:10001

EXPOSE 9108

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import redwatch; from redwatch.config import load_config; load_config()" || exit 1

ENTRYPOINT ["/usr/local/bin/redwatch-entrypoint"]
CMD ["run", "--loop"]
