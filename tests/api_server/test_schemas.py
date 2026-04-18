from __future__ import annotations

from datetime import datetime

from aisim.api_server.schemas import (
    CreateSessionRequest, SessionResponse, JobResponse,
    AnalyzeEventRequest, BranchCreateRequest,
)


def test_create_session_request_requires_scenario_path():
    req = CreateSessionRequest(scenario_path="scenarios/baseline.yaml")
    assert req.scenario_path == "scenarios/baseline.yaml"


def test_session_response_fields_present():
    resp = SessionResponse(
        session_id="abc",
        scenario="baseline",
        scenario_path="scenarios/baseline.yaml",
        created_at=datetime.now(),
        last_touched_at=datetime.now(),
        expires_at=datetime.now(),
        branch_count=0,
        world_rehydrated=True,
    )
    assert resp.session_id == "abc"
    data = resp.model_dump(mode="json")
    assert data["session_id"] == "abc"


def test_job_response_optional_fields():
    resp = JobResponse(
        job_id="job1",
        session_id=None,
        status="pending",
        endpoint="POST /api/ingest",
        submitted_at=datetime.now(),
    )
    assert resp.started_at is None
    assert resp.completed_at is None


def test_analyze_event_request_shape():
    req = AnalyzeEventRequest(
        event_type="sanction_imposed",
        source="usa",
        target="china",
        tick=100.0,
        payload={"severity": "heavy"},
    )
    assert req.payload["severity"] == "heavy"


def test_branch_create_request_optional_overrides():
    req = BranchCreateRequest(
        parent_id="main",
        fork_tick=100.0,
        name="no-sanction",
    )
    assert req.scenario_overrides is None
    req2 = BranchCreateRequest(
        parent_id="main",
        fork_tick=100.0,
        name="fork",
        scenario_overrides={"remove_events": ["x"]},
    )
    assert req2.scenario_overrides["remove_events"] == ["x"]
