# Contributing to RedWatch

Thank you for contributing to **RedWatch**!

## Development Setup

```bash
git clone https://github.com/redwatch-oss/redwatch.git
cd redwatch
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -e ".[all,dev]"
```

## Quality Gates

Before opening a pull request, ensure all checks pass:

```bash
ruff check src tests scripts
mypy src
pytest
cfn-lint infrastructure/cloudformation/main.yaml infrastructure/cloudformation/nested/*.yaml infrastructure/cloudformation/integrations/*.yaml
```

## Design Guidelines

- Keep all deployment methods powered by the shared `MonitoringEngine`.
- New collectors must inherit `BaseCollector`, include an independent `.sql` file in `sql/`, document compatibility in `redwatch.connectors.capabilities`, and include unit tests.
- Never embed AWS credentials or secrets in code, tests, or YAML examples.
- Maintain strict read-only behavior against Amazon Redshift.
