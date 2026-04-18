from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aisim.api_server.errors import (
    APIError, SessionNotFoundError, ValidationError,
    install_exception_handlers,
)


def _make_app():
    app = FastAPI()
    install_exception_handlers(app)

    @app.get("/test-404")
    def _not_found():
        raise SessionNotFoundError(session_id="abc123")

    @app.get("/test-validation")
    def _validation():
        raise ValidationError(message="bad input", details={"field": "tick"})

    @app.get("/test-generic")
    def _generic():
        raise APIError(code="GenericError", message="something broke",
                       status_code=500)

    return app


def test_session_not_found_returns_404_with_code():
    client = TestClient(_make_app())
    resp = client.get("/test-404")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "SessionNotFound"
    assert body["error"]["details"]["session_id"] == "abc123"


def test_validation_error_returns_400():
    client = TestClient(_make_app())
    resp = client.get("/test-validation")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "ValidationError"


def test_generic_api_error_uses_supplied_status():
    client = TestClient(_make_app())
    resp = client.get("/test-generic")
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "GenericError"
    assert resp.json()["error"]["message"] == "something broke"
