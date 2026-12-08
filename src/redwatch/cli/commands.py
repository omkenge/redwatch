"""Typer CLI entrypoint for RedWatch."""

from __future__ import annotations

import signal
import tempfile
import time
from pathlib import Path
from typing import Annotated, Any

import boto3
import typer
from botocore.exceptions import BotoCoreError, ClientError
from rich.console import Console
from rich.table import Table

from redwatch import __version__
from redwatch.cli.deployer import (
    build_dashboard_url,
    build_lambda_bundle,
    default_artifact_bucket_name,
    delete_stack,
    deploy_stack,
    ensure_artifact_bucket,
    get_stack_status,
    upload_deployment_assets,
)
from redwatch.cli.discovery import (
    discover_provisioned_clusters,
    discover_serverless_workgroups,
    run_validation_suite,
)
from redwatch.collectors.kpi import list_kpi_catalog
from redwatch.config import (
    build_default_config,
    dump_config_yaml,
    load_config,
)
from redwatch.config.schema import RedWatchConfig
from redwatch.dashboard import render_cloudwatch_dashboard_json, render_grafana_dashboard_json
from redwatch.exporters.prometheus import PrometheusExporter
from redwatch.runtime import build_monitoring_engine, create_boto_session
from redwatch.types import AuthMode, RedshiftDeploymentType
from redwatch.utils.errors import RedWatchError
from redwatch.utils.logging import configure_logging

app = typer.Typer(
    name="redwatch",
    help="RedWatch — Open-Source Amazon Redshift Observability Platform.",
    no_args_is_help=True,
)
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"RedWatch v{__version__}")
        raise typer.Exit()


@app.callback()
def root(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show RedWatch version and exit.",
        ),
    ] = False,
) -> None:
    """RedWatch CLI for configuring, validating, deploying, and running Redshift monitoring."""


def _interactive_build_config(
    *,
    region: str | None,
    deployment_type: RedshiftDeploymentType | None,
    target_id: str | None,
    database: str,
    db_user: str | None,
    secret_arn: str | None,
    environment: str,
    profile: str | None,
    non_interactive: bool,
) -> RedWatchConfig:
    chosen_region = region or (
        "us-east-1"
        if non_interactive
        else typer.prompt("AWS Region", default="us-east-1")
    )
    if deployment_type is not None:
        chosen_type = deployment_type
    elif non_interactive:
        chosen_type = RedshiftDeploymentType.PROVISIONED
    else:
        raw_type = typer.prompt(
            "Redshift deployment type (provisioned/serverless)",
            default="provisioned",
        )
        chosen_type = RedshiftDeploymentType(raw_type.strip().lower())

    sess = boto3.Session(region_name=chosen_region, profile_name=profile)
    discovered: list[str] = []
    if not non_interactive and target_id is None:
        if chosen_type == RedshiftDeploymentType.PROVISIONED:
            discovered = discover_provisioned_clusters(sess, chosen_region)
        else:
            discovered = discover_serverless_workgroups(sess, chosen_region)
        if discovered:
            console.print(f"[green]Discovered Redshift targets:[/green] {', '.join(discovered)}")

    default_target = discovered[0] if discovered else "analytics-cluster"
    chosen_target = target_id or (
        default_target
        if non_interactive
        else typer.prompt(
            "Cluster Identifier"
            if chosen_type == RedshiftDeploymentType.PROVISIONED
            else "Workgroup Name",
            default=default_target,
        )
    )

    chosen_db = (
        database
        if non_interactive
        else typer.prompt("Redshift database name", default=database)
    )
    chosen_auth = AuthMode.SECRETS_MANAGER if secret_arn else AuthMode.IAM
    chosen_user = db_user
    if chosen_type == RedshiftDeploymentType.PROVISIONED and chosen_auth == AuthMode.IAM:
        chosen_user = db_user or (
            "redwatch_monitor"
            if non_interactive
            else typer.prompt("Redshift IAM DB user", default="redwatch_monitor")
        )

    cfg = build_default_config(
        region=chosen_region,
        deployment_type=chosen_type,
        target_id=chosen_target,
        database=chosen_db,
        db_user=chosen_user,
        secret_arn=secret_arn,
        authentication=chosen_auth,
        environment=environment,
    )
    if profile:
        cfg = cfg.model_copy(update={"aws": cfg.aws.model_copy(update={"profile": profile})})
    return cfg


@app.command()
def init(
    output: Annotated[
        Path, typer.Option("--output", "-o", help="Output YAML path.")
    ] = Path("redwatch.yaml"),
    region: Annotated[str | None, typer.Option("--region", "-r", help="AWS region.")] = None,
    deployment_type: Annotated[
        RedshiftDeploymentType | None,
        typer.Option("--type", "-t", help="Redshift type: provisioned or serverless."),
    ] = None,
    target_id: Annotated[
        str | None,
        typer.Option("--target-id", help="Cluster identifier or serverless workgroup name."),
    ] = None,
    database: Annotated[
        str, typer.Option("--database", "-d", help="Redshift database name.")
    ] = "dev",
    db_user: Annotated[
        str | None, typer.Option("--db-user", help="Provisioned IAM DB user.")
    ] = None,
    secret_arn: Annotated[
        str | None, typer.Option("--secret-arn", help="Secrets Manager ARN.")
    ] = None,
    environment: Annotated[
        str, typer.Option("--env", help="Environment name.")
    ] = "production",
    profile: Annotated[
        str | None, typer.Option("--profile", help="Optional AWS CLI profile.")
    ] = None,
    non_interactive: Annotated[
        bool, typer.Option("--non-interactive", help="Skip interactive prompts.")
    ] = False,
    force: Annotated[
        bool, typer.Option("--force", "-f", help="Overwrite existing file.")
    ] = False,
) -> None:
    """Initialize a new RedWatch YAML configuration file."""
    if output.exists() and not force:
        console.print(f"[red]File already exists:[/red] {output}. Pass --force to overwrite.")
        raise typer.Exit(code=1)

    cfg = _interactive_build_config(
        region=region,
        deployment_type=deployment_type,
        target_id=target_id,
        database=database,
        db_user=db_user,
        secret_arn=secret_arn,
        environment=environment,
        profile=profile,
        non_interactive=non_interactive,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(dump_config_yaml(cfg), encoding="utf-8")
    console.print(f"[green]Generated RedWatch configuration:[/green] {output}")


@app.command()
def configure(
    config_file: Annotated[
        Path, typer.Option("--config", "-c", help="Path to redwatch.yaml.")
    ] = Path("redwatch.yaml"),
    enable_s3: Annotated[
        bool | None, typer.Option("--enable-s3/--disable-s3")
    ] = None,
    s3_bucket: Annotated[str | None, typer.Option("--s3-bucket")] = None,
    namespace: Annotated[str | None, typer.Option("--namespace")] = None,
    alert_email: Annotated[str | None, typer.Option("--alert-email")] = None,
    kpis: Annotated[
        str | None,
        typer.Option("--kpis", help="Comma-separated KPI names to enable, or 'all'."),
    ] = None,
) -> None:
    """Update or migrate an existing RedWatch YAML configuration file."""
    try:
        cfg = load_config(config_file)
    except RedWatchError as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    exporters = cfg.exporters
    if enable_s3 is not None or s3_bucket is not None:
        s3_cfg = exporters.s3.model_copy(
            update={
                **({"enabled": enable_s3} if enable_s3 is not None else {}),
                **({"bucket": s3_bucket} if s3_bucket is not None else {}),
            }
        )
        exporters = exporters.model_copy(update={"s3": s3_cfg})
    if namespace is not None:
        exporters = exporters.model_copy(
            update={"cloudwatch": exporters.cloudwatch.model_copy(update={"namespace": namespace})}
        )
    alerts = cfg.alerts
    if alert_email is not None:
        alerts = alerts.model_copy(update={"notification_email": alert_email})

    collectors = cfg.collectors
    if kpis is not None:
        raw_items = [item.strip() for item in kpis.split(",") if item.strip()]
        selected_kpis = [] if raw_items == ["all"] else raw_items
        collectors = collectors.model_copy(
            update={
                "kpi": collectors.kpi.model_copy(
                    update={"enabled": True, "enabled_kpis": selected_kpis}
                )
            }
        )

    updated = cfg.model_copy(
        update={"exporters": exporters, "alerts": alerts, "collectors": collectors}
    )
    config_file.write_text(dump_config_yaml(updated), encoding="utf-8")
    console.print(f"[green]Updated configuration:[/green] {config_file}")


@app.command()
def validate(
    config_file: Annotated[
        Path, typer.Option("--config", "-c", help="Path to redwatch.yaml.")
    ] = Path("redwatch.yaml"),
    skip_connectivity: Annotated[
        bool,
        typer.Option(
            "--skip-connectivity", help="Validate YAML & AWS creds without querying Redshift."
        ),
    ] = False,
) -> None:
    """Validate RedWatch config, AWS credentials, IAM permissions, and Redshift connectivity."""
    try:
        cfg = load_config(config_file)
    except RedWatchError as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    sess = create_boto_session(cfg)
    checks = run_validation_suite(cfg, sess, check_connectivity=not skip_connectivity)

    table = Table(title="RedWatch Validation Results")
    table.add_column("Check", style="bold")
    table.add_column("Status")
    table.add_column("Details")

    failed = False
    for chk in checks:
        if chk.passed and chk.warning_only:
            status_cell = "[yellow]WARN[/yellow]"
        elif chk.passed:
            status_cell = "[green]PASS[/green]"
        else:
            status_cell = "[red]FAIL[/red]"
            failed = True
        table.add_row(chk.name, status_cell, chk.detail)

    console.print(table)
    if failed:
        raise typer.Exit(code=1)


@app.command()
def deploy(
    config_file: Annotated[
        Path, typer.Option("--config", "-c", help="Path to redwatch.yaml.")
    ] = Path("redwatch.yaml"),
    artifact_bucket: Annotated[
        str | None,
        typer.Option("--artifact-bucket", help="S3 bucket to store templates & Lambda ZIP."),
    ] = None,
    prefix: Annotated[
        str, typer.Option("--prefix", help="S3 key prefix.")
    ] = "redwatch-aws",
    existing_role_arn: Annotated[
        str,
        typer.Option("--existing-role-arn", help="Optional pre-created IAM role ARN for Lambda."),
    ] = "",
    include_deps: Annotated[
        bool,
        typer.Option("--include-deps/--no-deps", help="Bundle pure-Python deps into Lambda ZIP."),
    ] = True,
    wait: Annotated[
        bool, typer.Option("--wait/--no-wait", help="Wait for CloudFormation completion.")
    ] = True,
) -> None:
    """Package assets, upload to S3, and deploy RedWatch CloudFormation infrastructure."""
    try:
        cfg = load_config(config_file)
        sess = create_boto_session(cfg)
        account_id = cfg.aws.account_id or str(
            sess.client("sts", region_name=cfg.aws.region).get_caller_identity()["Account"]
        )
        bucket = artifact_bucket or default_artifact_bucket_name(account_id, cfg.aws.region)
        ensure_artifact_bucket(sess, bucket, cfg.aws.region)

        with tempfile.TemporaryDirectory() as tmp:
            zip_path = build_lambda_bundle(Path(tmp) / "collector.zip", include_deps=include_deps)
            upload_deployment_assets(
                sess,
                bucket_name=bucket,
                prefix=prefix,
                region=cfg.aws.region,
                lambda_zip=zip_path,
            )

        result = deploy_stack(
            sess,
            cfg,
            templates_bucket=bucket,
            templates_prefix=prefix,
            existing_role_arn=existing_role_arn,
            wait=wait,
        )
        outputs = result.get("outputs", {})
        dash_name = outputs.get("DashboardName", f"{cfg.dashboard.name}-{cfg.project.environment}")
        console.print(f"[green]Deployment status:[/green] {result.get('status')}")
        console.print(f"[bold]Stack:[/bold] {result.get('stack_name')}")
        console.print(
            f"[bold]Dashboard URL:[/bold] {build_dashboard_url(cfg.aws.region, dash_name)}"
        )
    except RedWatchError as exc:
        console.print(f"[red]Deployment error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command()
def status(
    config_file: Annotated[
        Path, typer.Option("--config", "-c", help="Path to redwatch.yaml.")
    ] = Path("redwatch.yaml"),
) -> None:
    """Inspect deployed RedWatch CloudFormation stack status and outputs."""
    try:
        cfg = load_config(config_file)
        sess = create_boto_session(cfg)
        info = get_stack_status(sess, cfg)
    except RedWatchError as exc:
        console.print(f"[red]Status error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(f"[bold]Stack:[/bold] {info['stack_name']} — [cyan]{info['status']}[/cyan]")
    outputs: dict[str, Any] = info.get("outputs", {})
    if outputs:
        table = Table(title="Stack Outputs")
        table.add_column("Key", style="bold")
        table.add_column("Value")
        for k, v in sorted(outputs.items()):
            table.add_row(k, str(v))
        console.print(table)


@app.command()
def dashboard(
    config_file: Annotated[
        Path, typer.Option("--config", "-c", help="Path to redwatch.yaml.")
    ] = Path("redwatch.yaml"),
    publish: Annotated[
        bool,
        typer.Option("--publish", help="Push dashboard directly to Amazon CloudWatch."),
    ] = False,
    export_json: Annotated[
        Path | None,
        typer.Option("--export-json", help="Write CloudWatch dashboard JSON to a local file."),
    ] = None,
    grafana_json: Annotated[
        Path | None,
        typer.Option("--grafana-json", help="Write Grafana dashboard JSON to a local file."),
    ] = None,
) -> None:
    """Show dashboard URL, export dashboard JSON, or publish to CloudWatch."""
    try:
        cfg = load_config(config_file)
    except RedWatchError as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    cw_body = render_cloudwatch_dashboard_json(cfg)
    if export_json is not None:
        export_json.parent.mkdir(parents=True, exist_ok=True)
        export_json.write_text(cw_body, encoding="utf-8")
        console.print(f"[green]Wrote CloudWatch dashboard JSON:[/green] {export_json}")

    if grafana_json is not None:
        grafana_json.parent.mkdir(parents=True, exist_ok=True)
        grafana_json.write_text(render_grafana_dashboard_json(cfg), encoding="utf-8")
        console.print(f"[green]Wrote Grafana dashboard JSON:[/green] {grafana_json}")

    dash_name = f"{cfg.dashboard.name}-{cfg.project.environment}"
    if publish:
        if not cfg.dashboard.enabled:
            console.print(
                "[yellow]Dashboard publishing is disabled in config "
                "(dashboard.enabled=false).[/yellow]"
            )
            raise typer.Exit(code=1)
        try:
            sess = create_boto_session(cfg)
            cw = sess.client("cloudwatch", region_name=cfg.aws.region)
            cw.put_dashboard(DashboardName=dash_name, DashboardBody=cw_body)
            console.print(f"[green]Published CloudWatch dashboard:[/green] {dash_name}")
        except (ClientError, BotoCoreError) as exc:
            console.print(f"[red]CloudWatch dashboard publish error:[/red] {exc}")
            raise typer.Exit(code=1) from exc

    console.print(f"[bold]Dashboard URL:[/bold] {build_dashboard_url(cfg.aws.region, dash_name)}")


@app.command()
def kpis(
    config_file: Annotated[
        Path | None, typer.Option("--config", "-c", help="Optional path to redwatch.yaml.")
    ] = None,
    audience: Annotated[
        str | None,
        typer.Option(
            "--audience",
            "-a",
            help="Filter KPIs by audience (vp, data_engineering, finops, dba, developer).",
        ),
    ] = None,
) -> None:
    """List built-in and developer-configured Redshift KPIs."""
    selected: set[str] | None = None
    custom_kpis = []
    if config_file is not None and config_file.exists():
        try:
            cfg = load_config(config_file)
        except RedWatchError as exc:
            console.print(f"[red]Configuration error:[/red] {exc}")
            raise typer.Exit(code=1) from exc
        if cfg.collectors.kpi.enabled_kpis and "all" not in {
            x.lower() for x in cfg.collectors.kpi.enabled_kpis
        }:
            selected = set(cfg.collectors.kpi.enabled_kpis)
        custom_kpis = cfg.collectors.kpi.custom_kpis

    table = Table(title="RedWatch Redshift KPIs")
    table.add_column("KPI Name", style="bold", no_wrap=True)
    table.add_column("Source", no_wrap=True)
    table.add_column("Audience")
    table.add_column("Unit", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Description")

    for kpi_def in list_kpi_catalog(audience=audience):
        is_enabled = selected is None or kpi_def.name in selected
        table.add_row(
            kpi_def.name,
            "builtin",
            ", ".join(kpi_def.audience),
            kpi_def.unit.value,
            "[green]ENABLED[/green]" if is_enabled else "[dim]DISABLED[/dim]",
            kpi_def.description,
        )

    for custom in custom_kpis:
        if audience and audience.strip().lower() != custom.audience.lower():
            continue
        table.add_row(
            custom.name,
            "custom",
            custom.audience,
            custom.unit.value,
            "[green]ENABLED[/green]",
            custom.description or custom.sql,
        )

    console.print(table)


@app.command()
def upgrade(
    config_file: Annotated[
        Path, typer.Option("--config", "-c", help="Path to redwatch.yaml.")
    ] = Path("redwatch.yaml"),
    artifact_bucket: Annotated[str | None, typer.Option("--artifact-bucket")] = None,
    prefix: Annotated[str, typer.Option("--prefix")] = "redwatch-aws",
    existing_role_arn: Annotated[str, typer.Option("--existing-role-arn")] = "",
    include_deps: Annotated[bool, typer.Option("--include-deps/--no-deps")] = True,
) -> None:
    """Upgrade an existing RedWatch deployment using current package code and config."""
    deploy(
        config_file=config_file,
        artifact_bucket=artifact_bucket,
        prefix=prefix,
        existing_role_arn=existing_role_arn,
        include_deps=include_deps,
        wait=True,
    )


@app.command()
def uninstall(
    config_file: Annotated[
        Path, typer.Option("--config", "-c", help="Path to redwatch.yaml.")
    ] = Path("redwatch.yaml"),
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Confirm CloudFormation stack deletion.")
    ] = False,
    wait: Annotated[bool, typer.Option("--wait/--no-wait")] = True,
) -> None:
    """Uninstall RedWatch CloudFormation stack (retains historical S3 data buckets)."""
    try:
        cfg = load_config(config_file)
    except RedWatchError as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if not yes:
        confirmed = typer.confirm(
            f"Delete RedWatch stack '{cfg.project.name}-{cfg.project.environment}' "
            f"in {cfg.aws.region}?"
        )
        if not confirmed:
            raise typer.Abort()

    try:
        sess = create_boto_session(cfg)
        deleted = delete_stack(sess, cfg, wait=wait)
        console.print(f"[green]Deleted stack:[/green] {deleted}")
    except RedWatchError as exc:
        console.print(f"[red]Uninstall error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command()
def run(
    config_file: Annotated[
        Path | None, typer.Option("--config", "-c", help="Optional YAML path.")
    ] = None,
    loop: Annotated[
        bool, typer.Option("--loop", help="Run continuously on interval (Docker mode).")
    ] = False,
    interval: Annotated[
        int, typer.Option("--interval", min=30, help="Loop sleep seconds.")
    ] = 300,
    collectors: Annotated[
        str | None, typer.Option("--collectors", help="Comma-separated subset of collectors.")
    ] = None,
) -> None:
    """Execute the shared RedWatch MonitoringEngine locally or inside Docker."""
    try:
        cfg = load_config(config_file)
    except RedWatchError as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    configure_logging(cfg.runtime.log_level, json_format=cfg.runtime.json_logs)
    engine = build_monitoring_engine(cfg)

    if cfg.exporters.prometheus.enabled:
        prom = PrometheusExporter(config=cfg.exporters.prometheus)
        prom.start_server()

    stop_requested = False

    def _handle_signal(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    subset = [c.strip() for c in collectors.split(",") if c.strip()] if collectors else None

    while True:
        summary = engine.run_once(collectors=subset, force=not loop)
        console.print(
            f"Run {summary.correlation_id}: collected={summary.total_records_collected}, "
            f"exported={summary.total_records_exported}, violations={len(summary.violations)}"
        )
        if not loop or stop_requested:
            if summary.has_failures and not loop:
                raise typer.Exit(code=2)
            break
        for _ in range(interval):
            if stop_requested:
                break
            time.sleep(1)


def main() -> None:
    """Console script entrypoint."""
    app()
