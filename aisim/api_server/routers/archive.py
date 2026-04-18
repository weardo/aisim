from __future__ import annotations

from datetime import date as date_cls

from fastapi import APIRouter, Query

from aisim.api_server.errors import ValidationError
from aisim.evolution.gdelt_archive import GDELTArchive


router = APIRouter()


@router.get("/archive/dates")
def archive_dates(archive_path: str = Query(...)):
    archive = GDELTArchive(archive_path)
    return {"dates": [d.isoformat() for d in archive.list_dates()]}


@router.get("/archive/events")
def archive_events(
    archive_path: str = Query(...),
    date: str = Query(...),
    limit: int = Query(default=100, le=1000),
    offset: int = Query(default=0, ge=0),
):
    try:
        target = date_cls.fromisoformat(date)
    except ValueError:
        raise ValidationError(
            message=f"Invalid date {date!r}; expected YYYY-MM-DD",
            details={"date": date},
        )
    archive = GDELTArchive(archive_path)
    all_events = list(archive.read(target, target))
    page = all_events[offset:offset + limit]
    return {
        "archive_path": archive_path,
        "date": date,
        "total": len(all_events),
        "limit": limit,
        "offset": offset,
        "events": [
            {"event_id": e.event_id,
             "cameo_code": e.cameo_code,
             "aisim_event_type": e.aisim_event_type,
             "source_country": e.source_country,
             "target_country": e.target_country,
             "source_eid": e.source_eid,
             "target_eid": e.target_eid,
             "goldstein": e.goldstein,
             "num_mentions": e.num_mentions,
             "avg_tone": e.avg_tone,
             "source_url": e.source_url}
            for e in page
        ],
    }
