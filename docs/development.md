# Development Guide

## Local Environment

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[all,dev]"
```

## Running Quality Checks

```bash
# Lint
ruff check src tests scripts

# Strict Type Checking
mypy src

# Unit Tests & Coverage (80% minimum enforced)
pytest

# CloudFormation Validation
cfn-lint infrastructure/cloudformation/main.yaml infrastructure/cloudformation/nested/*.yaml infrastructure/cloudformation/integrations/*.yaml
```

## Building Release Artifacts Locally

```bash
python -m build
python scripts/build_release.py
```

## Optional Live AWS Integration Tests

```bash
export REDWATCH_RUN_INTEGRATION=1
export REDWATCH_CONFIG_PATH=redwatch.yaml
pytest -m integration tests/integration
```
