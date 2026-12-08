"""Build versioned RedWatch release ZIP bundles and SHA-256 checksums."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from redwatch import __version__  # noqa: E402
from redwatch.cli.deployer import build_lambda_bundle  # noqa: E402


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_zip_from_entries(output_zip: Path, entries: list[tuple[Path, str]]) -> Path:
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arcname in entries:
            if src.is_file():
                zf.write(src, arcname=arcname)
    return output_zip


def build_aws_release_zip(dist_dir: Path, version: str, *, include_lambda_deps: bool) -> Path:
    """Create redwatch-aws-<version>.zip matching the official S3 deployment layout."""
    lambda_zip = dist_dir / "lambda" / "collector.zip"
    build_lambda_bundle(lambda_zip, include_deps=include_lambda_deps)

    manifest = {
        "package": "redwatch-aws",
        "version": version,
        "built_at": datetime.now(UTC).isoformat(),
        "entrypoint": "cloudformation/main.yaml",
        "lambda_bundle": "lambda/collector.zip",
        "lambda_runtime": "python3.12",
        "lambda_handler": "handler.lambda_handler",
    }
    manifest_path = dist_dir / "_tmp_aws_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    entries: list[tuple[Path, str]] = [
        (ROOT / "infrastructure/cloudformation/main.yaml", "redwatch-aws/cloudformation/main.yaml"),
        (lambda_zip, "redwatch-aws/lambda/collector.zip"),
        (
            ROOT / "dashboards/redshift-dashboard.json",
            "redwatch-aws/dashboards/redshift-dashboard.json",
        ),
        (
            ROOT / "dashboards/redshift-serverless-dashboard.json",
            "redwatch-aws/dashboards/redshift-serverless-dashboard.json",
        ),
        (ROOT / "redwatch.example.yaml", "redwatch-aws/config/redwatch.example.yaml"),
        (
            ROOT / "infrastructure/policies/deployment-policy.json",
            "redwatch-aws/policies/deployment-policy.json",
        ),
        (
            ROOT / "infrastructure/policies/runtime-policy.json",
            "redwatch-aws/policies/runtime-policy.json",
        ),
        (ROOT / "docs/installation.md", "redwatch-aws/docs/INSTALL.md"),
        (ROOT / "docs/troubleshooting.md", "redwatch-aws/docs/TROUBLESHOOTING.md"),
        (manifest_path, "redwatch-aws/manifest.json"),
    ]

    for nested in sorted((ROOT / "infrastructure/cloudformation/nested").glob("*.yaml")):
        entries.append((nested, f"redwatch-aws/cloudformation/nested/{nested.name}"))

    for sql_file in sorted((ROOT / "sql").glob("*.sql")):
        entries.append((sql_file, f"redwatch-aws/sql/{sql_file.name}"))

    out_zip = dist_dir / f"redwatch-aws-{version}.zip"
    _write_zip_from_entries(out_zip, entries)
    manifest_path.unlink(missing_ok=True)
    return out_zip


def build_glue_iceberg_zip(dist_dir: Path, version: str) -> Path:
    """Create optional redwatch-glue-iceberg-<version>.zip starter package."""
    manifest = {
        "package": "redwatch-glue-iceberg",
        "version": version,
        "built_at": datetime.now(UTC).isoformat(),
        "glue_version": "4.0",
        "datalake_formats": "iceberg",
        "note": "Uses AWS Glue bundled Iceberg runtime; no conflicting JARs packaged.",
    }
    manifest_path = dist_dir / "_tmp_glue_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    entries: list[tuple[Path, str]] = [
        (
            ROOT / "src/redwatch/integrations/glue/iceberg_job.py",
            "redwatch-glue-iceberg/scripts/iceberg_job.py",
        ),
        (
            ROOT / "src/redwatch/integrations/iceberg/examples.sql",
            "redwatch-glue-iceberg/sql/examples.sql",
        ),
        (
            ROOT / "infrastructure/cloudformation/integrations/glue-iceberg.yaml",
            "redwatch-glue-iceberg/cloudformation/glue-iceberg.yaml",
        ),
        (
            ROOT / "examples/glue-iceberg.example.yaml",
            "redwatch-glue-iceberg/config/glue-iceberg.example.yaml",
        ),
        (ROOT / "docs/glue-iceberg.md", "redwatch-glue-iceberg/docs/GLUE_ICEBERG.md"),
        (manifest_path, "redwatch-glue-iceberg/manifest.json"),
    ]
    out_zip = dist_dir / f"redwatch-glue-iceberg-{version}.zip"
    _write_zip_from_entries(out_zip, entries)
    manifest_path.unlink(missing_ok=True)
    return out_zip


def write_checksums(dist_dir: Path) -> Path:
    """Write SHA256SUMS.txt for all release artifacts in dist_dir."""
    checksum_file = dist_dir / "SHA256SUMS.txt"
    lines: list[str] = []
    for artifact in sorted(dist_dir.iterdir()):
        if artifact.is_file() and artifact.name != "SHA256SUMS.txt":
            lines.append(f"{_sha256_file(artifact)}  {artifact.name}")
    checksum_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return checksum_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Build RedWatch release bundles.")
    parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--version", default=__version__)
    parser.add_argument(
        "--include-lambda-deps",
        action="store_true",
        help="Install pure-Python runtime deps into Lambda collector.zip (requires PyPI access).",
    )
    args = parser.parse_args()

    aws_zip = build_aws_release_zip(
        args.dist_dir, args.version, include_lambda_deps=args.include_lambda_deps
    )
    glue_zip = build_glue_iceberg_zip(args.dist_dir, args.version)
    sums = write_checksums(args.dist_dir)
    print(f"Built: {aws_zip}")
    print(f"Built: {glue_zip}")
    print(f"Checksums: {sums}")


if __name__ == "__main__":
    main()
