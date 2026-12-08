# Installation Guide

Redwatch requires **Python 3.10+**.

```bash
# Base SDK (Redshift Data API + CloudWatch + SQLite history + JSON export)
pip install Redwatch

# Direct host/port PostgreSQL-protocol connections
pip install "Redwatch[direct]"

# Optional PostgreSQL historical store
pip install "Redwatch[postgres]"

# Optional Pandas DataFrame conversion
pip install "Redwatch[pandas]"

# Optional Parquet export
pip install "Redwatch[parquet]"

# All optional extras
pip install "Redwatch[all]"
```

From source:
```bash
pip install -e ".[dev]"
```

## Publishing to PyPI (`pip install Redwatch`)

### Option 1: Automated GitHub Actions Trusted Publishing (Recommended)

1. On PyPI (`https://pypi.org/manage/account/publishing/`), add a **Pending Publisher**:
   - **PyPI Project Name**: `Redwatch`
   - **Owner**: `omkenge`
   - **Repository name**: `redwatch`
   - **Workflow name**: `publish.yml`
   - **Environment name**: `pypi` (and optionally `testpypi` on TestPyPI)
2. In your GitHub repository **Settings → Environments**, create environments named `pypi` and `testpypi`.
3. Create and push a version tag (for example `git tag v1.0.0 && git push origin v1.0.0`) or publish a GitHub Release, or run **Actions → Publish Redwatch to PyPI → Run workflow**.

### Option 2: Manual CLI Build & Upload

```bash
pip install --upgrade build twine
python -m build
twine check dist/*
twine upload dist/*
```

> If `Redwatch` is already claimed on PyPI when uploading, set a unique `[project].name` in `pyproject.toml` (for example `redwatch-observability` or `omkenge-redwatch`), rebuild `dist/`, and upload again.

