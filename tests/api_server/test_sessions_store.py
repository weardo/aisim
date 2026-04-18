from __future__ import annotations

import tempfile
import time
from pathlib import Path

import pytest

from aisim.api_server.db import init_schema, open_connection
from aisim.api_server.sessions import SessionStore


@pytest.fixture
def store(ephemeral_db_path, tmp_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    branches_root = str(tmp_path / "branches")
    s = SessionStore(conn, branches_root=branches_root, ttl_seconds=1800)
    yield s
    s.shutdown()


def test_create_session_persists_row(store):
    sess = store.create("scenarios/baseline.yaml")
    assert sess.session_id
    fetched = store.get(sess.session_id)
    assert fetched is not None
    assert fetched.scenario_path == "scenarios/baseline.yaml"


def test_get_unknown_session_returns_none(store):
    assert store.get("does-not-exist") is None


def test_delete_session_removes_row(store):
    sess = store.create("scenarios/baseline.yaml")
    store.delete(sess.session_id)
    assert store.get(sess.session_id) is None


def test_touch_updates_last_touched_at(store):
    sess = store.create("scenarios/baseline.yaml")
    original = store.get(sess.session_id).last_touched_at
    time.sleep(0.05)
    store.touch(sess.session_id)
    updated = store.get(sess.session_id).last_touched_at
    assert updated > original


def test_expired_sessions_purged_by_gc(ephemeral_db_path, tmp_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    branches_root = str(tmp_path / "branches")
    store = SessionStore(conn, branches_root=branches_root, ttl_seconds=0)
    sess = store.create("scenarios/baseline.yaml")
    time.sleep(0.05)
    store.gc()
    assert store.get(sess.session_id) is None
    store.shutdown()


def test_list_returns_summaries(store):
    sess1 = store.create("scenarios/baseline.yaml")
    sess2 = store.create("scenarios/sanctions_cascade.yaml")
    ids = {s.session_id for s in store.list()}
    assert sess1.session_id in ids
    assert sess2.session_id in ids
