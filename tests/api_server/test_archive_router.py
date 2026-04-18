from __future__ import annotations
from datetime import date
from fastapi.testclient import TestClient
from aisim.api_server.app import create_app
from aisim.evolution.gdelt_archive import GDELTArchive


def _client(db, tmp):
    return TestClient(create_app(db_path=db, branches_root=str(tmp / "branches")))


def _sample_event(event_id="EV1"):
    return {
        "event_id": event_id, "date": "2026-02-15",
        "cameo_code": "172", "aisim_event_type": "sanction_imposed",
        "source_country": "USA", "target_country": "RUS",
        "source_eid": None, "target_eid": None,
        "goldstein": -5.0, "num_mentions": 20,
        "avg_tone": -4.0, "source_url": "https://example.com/x",
    }


def test_archive_dates_empty(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    archive_path = str(tmp_path / "archive")
    resp = client.get(f"/api/archive/dates?archive_path={archive_path}")
    assert resp.status_code == 200
    assert resp.json()["dates"] == []


def test_archive_dates_after_write(ephemeral_db_path, tmp_path):
    archive_path = str(tmp_path / "archive")
    archive = GDELTArchive(archive_path)
    archive.write([_sample_event()], date(2026, 2, 15))
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.get(f"/api/archive/dates?archive_path={archive_path}")
    assert resp.status_code == 200
    assert "2026-02-15" in resp.json()["dates"]


def test_archive_events_paginated(ephemeral_db_path, tmp_path):
    archive_path = str(tmp_path / "archive")
    archive = GDELTArchive(archive_path)
    archive.write(
        [_sample_event(event_id=f"EV{i}") for i in range(5)],
        date(2026, 2, 15),
    )
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.get(
        f"/api/archive/events"
        f"?archive_path={archive_path}&date=2026-02-15&limit=2&offset=0"
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["events"]) == 2
    assert data["total"] == 5
