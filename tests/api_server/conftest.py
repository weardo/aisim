from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# The module-level `app = create_app()` in app.py runs at import time and
# tries to open the default DuckDB path.  Point it at an isolated temp file
# so that parallel test workers don't contend on the same lock.
_ISOLATION_DB = tempfile.mktemp(suffix="_pytest_isolation.db")
os.environ.setdefault("AISIM_DB_PATH", _ISOLATION_DB)


@pytest.fixture
def ephemeral_db_path(tmp_path: Path) -> str:
    """Temp path for a per-test DuckDB file."""
    return str(tmp_path / "api_state.db")
