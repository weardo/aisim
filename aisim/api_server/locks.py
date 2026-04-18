from __future__ import annotations

"""Per-session asyncio lock registry.

Provides a single ``get_session_lock`` helper that lazily creates one
``asyncio.Lock`` per session_id and stores it on ``app.state.session_locks``.

Design notes:
- Locks are created lazily (on first request) so they are always bound to the
  running event loop — creating them at app startup would capture the wrong
  loop in test environments that spin up a fresh loop per test.
- ``app.state.session_locks`` is a plain dict; access is safe because FastAPI
  runs the async event loop in a single thread (the event loop thread) and
  dict reads/writes in CPython are effectively atomic for the key operations
  used here.
"""

import asyncio

from fastapi import FastAPI


def get_session_lock(app: FastAPI, session_id: str) -> asyncio.Lock:
    """Return the ``asyncio.Lock`` for *session_id*, creating it if necessary.

    The lock is stored in ``app.state.session_locks`` and lives for the
    lifetime of the process (or until explicitly removed).  It is fine to
    keep stale entries — they are small and the lock is not re-acquired once
    a session is gone.
    """
    locks: dict[str, asyncio.Lock] = app.state.session_locks
    lock = locks.get(session_id)
    if lock is None:
        lock = asyncio.Lock()
        locks[session_id] = lock
    return lock
