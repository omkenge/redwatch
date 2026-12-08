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
