from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def ephemeral_db_path(tmp_path: Path) -> str:
    """Temp path for a per-test DuckDB file."""
    return str(tmp_path / "api_state.db")
