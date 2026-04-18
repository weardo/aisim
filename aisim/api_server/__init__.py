"""Phase 7A REST API layer — session-scoped, async, persistent."""

from aisim.api_server.app import app  # re-export for back-compat importers

__all__ = ["app"]
