from __future__ import annotations

from fastapi import APIRouter, Request

from aisim.api_server.errors import JobNotFoundError


router = APIRouter()


def _to_response(job) -> dict:
    return {
        "job_id": job.job_id,
        "session_id": job.session_id,
        "status": job.status,
        "endpoint": job.endpoint,
        "submitted_at": job.submitted_at.isoformat() + "Z" if job.submitted_at else None,
        "started_at": job.started_at.isoformat() + "Z" if job.started_at else None,
        "completed_at": job.completed_at.isoformat() + "Z" if job.completed_at else None,
        "progress": job.progress,
        "result": job.result,
        "error": job.error,
    }


@router.get("/job/{job_id}")
def get_job(job_id: str, request: Request):
    registry = request.app.state.jobs
    job = registry.get(job_id)
    if job is None:
        raise JobNotFoundError(job_id)
    return _to_response(job)


@router.delete("/job/{job_id}")
def cancel_job(job_id: str, request: Request):
    registry = request.app.state.jobs
    job = registry.get(job_id)
    if job is None:
        raise JobNotFoundError(job_id)
    cancelled = registry.cancel(job_id)
    return {"cancelled": cancelled, "job_id": job_id}
