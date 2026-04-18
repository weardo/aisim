from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_app_boots_with_docs_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/docs")
    assert resp.status_code == 200


def test_health_endpoint_works(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_error_handler_formats_apierror(ephemeral_db_path, tmp_path):
    from aisim.api_server.errors import SessionNotFoundError

    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))

    @app.get("/_test-err")
    def _throw():
        raise SessionNotFoundError("x")

    client = TestClient(app)
    resp = client.get("/_test-err")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "SessionNotFound"


def test_app_state_has_dependencies(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    assert app.state.db is not None
    assert app.state.sessions is not None
    assert app.state.jobs is not None
    assert app.state.audit_queue is not None
