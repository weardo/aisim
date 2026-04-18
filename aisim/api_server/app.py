from __future__ import annotations

import importlib
import os
import pkgutil

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aisim.api_server.audit import AuditMiddleware, AuditQueue, vacuum_old
from aisim.api_server.db import init_schema, open_connection
from aisim.api_server.errors import install_exception_handlers
from aisim.api_server.jobs import JobRegistry
from aisim.api_server.sessions import SessionStore
from aisim.api_server.state_cache import StateCache


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _discover_and_register_routers(app: FastAPI) -> None:
    """Auto-discover router modules under aisim.api_server.routers and
    register them. Any module with a top-level `router: APIRouter`
    attribute gets included with /api prefix and its module name as a
    tag. Allows Tasks 8-17 to drop router files without editing app.py."""
    from aisim.api_server import routers as routers_pkg

    for _, name, _ in pkgutil.iter_modules(routers_pkg.__path__):
        if name.startswith("_"):
            continue
        module = importlib.import_module(f"{routers_pkg.__name__}.{name}")
        router = getattr(module, "router", None)
        if router is not None:
            app.include_router(router, prefix="/api", tags=[name])


def create_app(
    db_path: str | None = None,
    branches_root: str | None = None,
) -> FastAPI:
    db_path = db_path or _env("AISIM_DB_PATH", "data/api_state.db")
    branches_root = branches_root or _env(
        "AISIM_BRANCHES_ROOT", "data/branches",
    )
    max_workers = int(_env("AISIM_MAX_WORKERS", "4"))
    session_ttl = int(_env("AISIM_SESSION_TTL_SECONDS", "1800"))
    job_ttl = int(_env("AISIM_JOB_TTL_SECONDS", "3600"))
    audit_retention = int(_env("AISIM_AUDIT_RETENTION_DAYS", "30"))
    audit_flush = float(_env("AISIM_AUDIT_FLUSH_INTERVAL_SEC", "2"))
    cors = _env("AISIM_CORS_ORIGINS",
                "http://localhost:5173,http://localhost:3000").split(",")

    conn = open_connection(db_path)
    init_schema(conn)
    vacuum_old(conn, retention_days=audit_retention)

    sessions = SessionStore(conn, branches_root=branches_root,
                             ttl_seconds=session_ttl)
    jobs = JobRegistry(conn, max_workers=max_workers,
                        job_ttl_seconds=job_ttl)
    audit_queue = AuditQueue(conn, flush_interval=audit_flush)
    audit_queue.start()

    app = FastAPI(title="AISim API", version="0.2.0")

    app.state.db = conn
    app.state.sessions = sessions
    app.state.jobs = jobs
    app.state.audit_queue = audit_queue
    app.state.audit_retention_days = audit_retention
    app.state.state_cache = StateCache()
    # Per-session asyncio locks for world-reading endpoints.
    # Populated lazily on first request via get_session_lock() in locks.py.
    app.state.session_locks: dict = {}

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(AuditMiddleware, queue=audit_queue)

    install_exception_handlers(app)

    @app.get("/health")
    def health():
        return {"ok": True}

    # Auto-discover + register routers
    _discover_and_register_routers(app)

    @app.on_event("shutdown")
    def _on_shutdown():
        audit_queue.stop()
        jobs.shutdown()
        sessions.shutdown()

    return app


# For `uvicorn aisim.api_server.app:app`
app = create_app()
