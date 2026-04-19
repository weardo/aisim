from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


# ------------------------------------------------------------------
# Sessions
# ------------------------------------------------------------------

class GdeltRange(BaseModel):
    start: str  # ISO date
    end: str


class CustomEvent(BaseModel):
    tick: int
    type: str
    source: str | None = None
    target: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class CreateSessionRequest(BaseModel):
    # Shortcut — load an existing scenario YAML
    scenario_path: str | None = None

    # Composed session (used when scenario_path is None)
    base_data: str | None = None
    duration_ticks: int | None = None
    name: str | None = None
    gdelt_range: GdeltRange | None = None
    events: list[CustomEvent] = Field(default_factory=list)

    @field_validator('events', mode='before')
    @classmethod
    def validate_events(cls, v):
        return v or []


class SaveScenarioRequest(BaseModel):
    filename: str
    base_data: str
    duration_ticks: int
    name: str | None = None
    gdelt_range: GdeltRange | None = None
    events: list[CustomEvent] = Field(default_factory=list)

    @field_validator('filename')
    @classmethod
    def clean_filename(cls, v: str) -> str:
        v = v.strip()
        if not v.endswith('.yaml'):
            v += '.yaml'
        # Only alphanumeric, dash, underscore, dot
        if not re.match(r'^[A-Za-z0-9_.-]+$', v):
            raise ValueError('filename must contain only letters, numbers, _, -, .')
        return v

    @field_validator('events', mode='before')
    @classmethod
    def validate_events(cls, v):
        return v or []


class SessionResponse(BaseModel):
    session_id: str
    scenario: str
    scenario_path: str
    created_at: datetime
    last_touched_at: datetime
    expires_at: datetime
    branch_count: int = 0
    world_rehydrated: bool = True


# ------------------------------------------------------------------
# Jobs
# ------------------------------------------------------------------

class JobResponse(BaseModel):
    job_id: str
    session_id: str | None = None
    status: Literal["pending", "running", "done", "failed", "cancelled"]
    endpoint: str
    submitted_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    progress: float | None = None
    result: Any | None = None
    error: dict[str, Any] | None = None


class CancelJobResponse(BaseModel):
    cancelled: bool
    job_id: str


# ------------------------------------------------------------------
# Scenarios
# ------------------------------------------------------------------

class SimulateRequest(BaseModel):
    duration_ticks: int | None = None


class AnalyzeEventRequest(BaseModel):
    event_type: str
    source: str | None = None
    target: str | None = None
    tick: float
    payload: dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------------
# Branches
# ------------------------------------------------------------------

class BranchCreateRequest(BaseModel):
    parent_id: str
    fork_tick: float
    name: str
    scenario_overrides: dict[str, Any] | None = None


class BranchResponse(BaseModel):
    id: str
    name: str
    parent_id: str | None
    fork_tick: float
    last_tick: float
    created_at: str
    kind: str


# ------------------------------------------------------------------
# Phase 6
# ------------------------------------------------------------------

class MatchPredictionsRequest(BaseModel):
    archive_path: str


class RecalibrateRequest(BaseModel):
    archive_path: str
    n_calls: int = 25
    quick: bool = False


class IngestRequest(BaseModel):
    days: int = 1
    archive_path: str
    report_unmapped: bool = False
    follow: bool = False
    interval_seconds: int = 900


# ------------------------------------------------------------------
# Generic job submission response (for async endpoints)
# ------------------------------------------------------------------

class SubmittedResponse(BaseModel):
    job_id: str
