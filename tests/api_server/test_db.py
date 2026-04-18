from __future__ import annotations

import duckdb
import pytest

from aisim.api_server.db import init_schema, open_connection


def test_init_schema_creates_all_three_tables(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    tables = {
        row[0] for row in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main'"
        ).fetchall()
    }
    assert "sessions" in tables
    assert "jobs" in tables
    assert "api_audit_log" in tables


def test_init_schema_is_idempotent(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    init_schema(conn)  # should not raise
    tables = {
        row[0] for row in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main'"
        ).fetchall()
    }
    assert "sessions" in tables


def test_sessions_indexes_exist(ephemeral_db_path):
    """audit log queries need the timestamp and session_id indexes."""
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    indexes = {
        row[0] for row in conn.execute(
            "SELECT index_name FROM duckdb_indexes()"
        ).fetchall()
    }
    assert "idx_audit_timestamp" in indexes
    assert "idx_audit_session" in indexes
    assert "idx_jobs_session" in indexes
