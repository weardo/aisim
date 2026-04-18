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
def delete_job(job_id: str, request: Request):
    registry = request.app.state.jobs
    job = registry.get(job_id)
    if job is None:
        raise JobNotFoundError(job_id)
    try:
        status = registry.cancel(job_id)
    except KeyError:
        raise JobNotFoundError(job_id)
    return {"cancelled": status in ("cancelled", "cancelling"), "job_id": job_id, "status": status}


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, request: Request):
    """Cancel a queued or running job.

    For pending jobs, the future is cancelled immediately and status becomes
    'cancelled'.  For running jobs that cannot be preempted, status becomes
    'cancelling' and a cooperative flag is set so the job runner cleans up
    after the current fn() call returns.
    """
    registry = request.app.state.jobs
    try:
        status = registry.cancel(job_id)
    except KeyError:
        raise JobNotFoundError(job_id)
    return {"job_id": job_id, "status": status}
