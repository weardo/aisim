from __future__ import annotations

from fastapi import APIRouter, Query, Request

from aisim.api_server.db import db_execute

router = APIRouter()


@router.get("/calibration/signatures")
def list_signatures(request: Request, min_samples: int = Query(5, ge=0)):
    duck = request.app.state.db
    try:
        rows = db_execute(
            duck,
            "SELECT path_signature, confirmed, missed, "
            "CAST(confirmed AS DOUBLE) / NULLIF(confirmed + missed, 0) AS accuracy "
            "FROM path_signature_counts "
            "WHERE confirmed + missed >= ? "
            "ORDER BY accuracy DESC NULLS LAST",
            [min_samples],
        )
    except Exception as exc:
        return {"signatures": [], "error": str(exc)}
    return {
        "signatures": [
            {
                "path_signature": r[0],
                "confirmed": int(r[1]),
                "missed": int(r[2]),
                "accuracy": r[3],
            }
            for r in rows
        ]
    }
