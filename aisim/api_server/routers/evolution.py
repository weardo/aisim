from __future__ import annotations
from fastapi import APIRouter, Request
from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import (
    IngestRequest, MatchPredictionsRequest, RecalibrateRequest,
)

router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.post("/session/{session_id}/match-predictions", status_code=202)
def match_predictions(session_id: str, req: MatchPredictionsRequest, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        from aisim.api import match_predictions as _mp
        world = sess.get_world()
        report = _mp(world, req.archive_path)
        return {
            "confirmed": len(report.confirmed),
            "missed": len(report.missed),
            "surprise": len(report.surprise),
            "pending": len(report.pending),
            "accuracy": report.accuracy(),
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/match-predictions",
        session_id=session_id, request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.post("/session/{session_id}/recalibrate", status_code=202)
def recalibrate(session_id: str, req: RecalibrateRequest, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs
    n_calls = 5 if req.quick else req.n_calls

    def _run():
        from aisim.api import recalibrate as _rc
        report = _rc(sess.scenario_path, req.archive_path, n_calls=n_calls)
        return {
            "scenario": report.scenario,
            "iterations": report.iterations,
            "before_loss": report.before_loss,
            "after_loss": report.after_loss,
            "changed_coefficients": report.changed_coefficients,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/recalibrate",
        session_id=session_id, request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.post("/ingest", status_code=202)
def ingest(req: IngestRequest, request: Request):
    registry = request.app.state.jobs

    def _run():
        from aisim.data.gdelt import fetch_recent_events, report_unmapped
        from aisim.evolution.gdelt_archive import GDELTArchive
        from datetime import date

        events = fetch_recent_events(days_back=req.days)
        unmapped = report_unmapped(events) if req.report_unmapped else None
        archive = GDELTArchive(req.archive_path)
        by_date: dict = {}
        for e in events:
            d = e.get("date")
            by_date.setdefault(d, []).append(e)
        for d, day_events in by_date.items():
            archive.write(day_events, date.fromisoformat(d))
        return {
            "events_ingested": len(events),
            "days_covered": req.days,
            "unmapped_report": unmapped,
        }

    job_id = registry.submit(
        fn=_run, endpoint="POST /api/ingest",
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}
