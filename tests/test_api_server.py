from fastapi.testclient import TestClient
from aisim.api_server import app

client = TestClient(app)

def test_list_scenarios():
    r = client.get("/api/scenarios")
    assert r.status_code == 200
    assert "sanctions_cascade" in r.json()["scenarios"]

def test_list_nations():
    r = client.get("/api/nations")
    assert r.status_code == 200
    assert "usa" in r.json()["nations"]

def test_list_rules():
    r = client.get("/api/rules")
    assert r.status_code == 200
    assert "rules" in r.json()

def test_list_coefficients():
    r = client.get("/api/coefficients")
    assert r.status_code == 200
    assert len(r.json()["coefficients"]) >= 22
