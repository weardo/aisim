from __future__ import annotations

import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import duckdb

from aisim.api_server.db import db_execute, db_execute_one


@dataclass
class Session:
    session_id: str
    scenario: str
    scenario_path: str
    created_at: datetime
    last_touched_at: datetime
    ttl_seconds: int
    kuzu_dir: str | None = None
    branch_root: str | None = None
    _world: Any = field(default=None, repr=False, compare=False)
    _branch_manager: Any = field(default=None, repr=False, compare=False)

    @property
    def expires_at(self) -> datetime:
        return self.last_touched_at + timedelta(seconds=self.ttl_seconds)

    def get_world(self):
        """Lazy-rehydrate World from scenario_path on first access."""
        if self._world is None:
            from aisim.world import World
            self._world = World.from_scenario(self.scenario_path)
        return self._world

    def get_branch_manager(self):
        """Lazy-create BranchManager rooted at this session's branch_root."""
        if self._branch_manager is None:
            from aisim.engine.branch_manager import BranchManager
            self._branch_manager = BranchManager(root_dir=self.branch_root)
        return self._branch_manager

    def cleanup(self) -> None:
        """Release World + remove per-session dirs."""
        if self._world is not None:
            try:
                self._world.cleanup()
            except Exception:
                pass
            self._world = None
        import shutil
        if self.branch_root and os.path.isdir(self.branch_root):
            shutil.rmtree(self.branch_root, ignore_errors=True)


class SessionStore:
    def __init__(
        self,
        conn: duckdb.DuckDBPyConnection,
        branches_root: str,
        ttl_seconds: int = 1800,
    ) -> None:
        self._conn = conn
        self._root = branches_root
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._cache: dict[str, Session] = {}
        os.makedirs(self._root, exist_ok=True)

    def create(self, scenario_path: str) -> Session:
        session_id = uuid.uuid4().hex
        now = datetime.utcnow()
        branch_root = os.path.join(self._root, session_id)
        os.makedirs(branch_root, exist_ok=True)
        scenario = os.path.splitext(os.path.basename(scenario_path))[0]
        with self._lock:
            db_execute(
                self._conn,
                "INSERT INTO sessions (session_id, scenario_path, "
                "created_at, last_touched_at, ttl_seconds, branch_root) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [session_id, scenario_path, now, now, self._ttl, branch_root],
            )
        sess = Session(
            session_id=session_id, scenario=scenario,
            scenario_path=scenario_path, created_at=now,
            last_touched_at=now, ttl_seconds=self._ttl,
            branch_root=branch_root,
        )
        self._cache[session_id] = sess
        return sess

    def get(self, session_id: str) -> Session | None:
        if session_id in self._cache:
            return self._cache[session_id]
        row = db_execute_one(
            self._conn,
            "SELECT session_id, scenario_path, created_at, last_touched_at, "
            "ttl_seconds, kuzu_dir, branch_root FROM sessions WHERE session_id = ?",
            [session_id],
        )
        if row is None:
            return None
        scenario = os.path.splitext(os.path.basename(row[1]))[0]
        sess = Session(
            session_id=row[0], scenario=scenario, scenario_path=row[1],
            created_at=row[2], last_touched_at=row[3],
            ttl_seconds=row[4], kuzu_dir=row[5], branch_root=row[6],
        )
        self._cache[session_id] = sess
        return sess

    def touch(self, session_id: str) -> None:
        now = datetime.utcnow()
        with self._lock:
            db_execute(
                self._conn,
                "UPDATE sessions SET last_touched_at = ? WHERE session_id = ?",
                [now, session_id],
            )
        if session_id in self._cache:
            self._cache[session_id].last_touched_at = now

    def delete(self, session_id: str) -> None:
        sess = self.get(session_id)
        if sess is not None:
            sess.cleanup()
        with self._lock:
            db_execute(
                self._conn,
                "DELETE FROM sessions WHERE session_id = ?", [session_id],
            )
        self._cache.pop(session_id, None)

    def list(self) -> list[Session]:
        rows = db_execute(
            self._conn,
            "SELECT session_id, scenario_path, created_at, last_touched_at, "
            "ttl_seconds, kuzu_dir, branch_root FROM sessions "
            "ORDER BY last_touched_at DESC",
        )
        return [
            Session(
                session_id=r[0],
                scenario=os.path.splitext(os.path.basename(r[1]))[0],
                scenario_path=r[1], created_at=r[2], last_touched_at=r[3],
                ttl_seconds=r[4], kuzu_dir=r[5], branch_root=r[6],
            )
            for r in rows
        ]

    def gc(self) -> int:
        """Delete sessions whose last_touched_at + ttl has passed."""
        rows = db_execute(
            self._conn,
            "SELECT session_id FROM sessions "
            "WHERE last_touched_at + INTERVAL (ttl_seconds) SECOND < NOW()",
        )
        count = 0
        for (session_id,) in rows:
            self.delete(session_id)
            count += 1
        return count

    def shutdown(self) -> None:
        for sess in list(self._cache.values()):
            sess.cleanup()
        self._cache.clear()
