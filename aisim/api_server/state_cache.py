from __future__ import annotations

"""In-process LRU cache for GET /session/{id}/state?tick=N responses.

State snapshots at a given (session_id, tick) are immutable once written, so
caching them avoids repeated Parquet + Kuzu I/O for the same tick across
concurrent requests (e.g. EntityView fans out 20 parallel tick-snapshot calls).

The cache is intentionally simple:
- Thread-safe via a single ``threading.Lock``.
- LRU eviction when ``maxsize`` is exceeded.
- Per-session invalidation on ``DELETE /session/{id}``.
- Error responses (dicts containing an ``"error"`` key) are never cached.
"""

from collections import OrderedDict
from threading import Lock


class StateCache:
    """Thread-safe LRU cache keyed by ``(session_id, tick)``."""

    def __init__(self, maxsize: int = 1000) -> None:
        self._data: OrderedDict[tuple[str, int], dict] = OrderedDict()
        self._lock = Lock()
        self._maxsize = maxsize

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def get(self, session_id: str, tick: int) -> dict | None:
        """Return the cached response or ``None`` on a miss.

        Moves the entry to the MRU position on a hit.
        """
        with self._lock:
            key = (session_id, tick)
            if key not in self._data:
                return None
            self._data.move_to_end(key)
            return self._data[key]

    def put(self, session_id: str, tick: int, value: dict) -> None:
        """Store *value* under ``(session_id, tick)``.

        Silently ignores error responses (dicts with an ``"error"`` key) so
        transient failures can be retried without poisoning the cache.
        Evicts the LRU entry when the cache exceeds ``maxsize``.
        """
        if "error" in value:
            return
        with self._lock:
            key = (session_id, tick)
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self._maxsize:
                self._data.popitem(last=False)

    def invalidate_session(self, session_id: str) -> None:
        """Drop all entries for *session_id* (called on session deletion)."""
        with self._lock:
            keys_to_drop = [k for k in self._data if k[0] == session_id]
            for k in keys_to_drop:
                del self._data[k]

    # ------------------------------------------------------------------
    # Introspection helpers (tests / health endpoints)
    # ------------------------------------------------------------------

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    def clear(self) -> None:
        """Remove all entries (useful in tests to reset shared state)."""
        with self._lock:
            self._data.clear()
