from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request

from aisim.api_server.db import db_execute, db_execute_one


router = APIRouter()

# Project root: aisim package's parent directory.
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_SCENARIOS_DIR = _PROJECT_ROOT / "scenarios"


@router.get("/scenarios")
def list_scenarios():
    if not _SCENARIOS_DIR.is_dir():
        return {"scenarios": []}
    names = sorted(p.stem for p in _SCENARIOS_DIR.glob("*.yaml"))
    return {"scenarios": names}


@router.get("/nations")
def list_nations():
    from aisim.data.gdelt import COUNTRY_MAP
    return {"nations": sorted(set(COUNTRY_MAP.values()))}


@router.get("/rules")
def list_rules():
    return {"rules": [],
            "note": "Rules are scenario-specific; query via session."}


@router.get("/coefficients")
def list_coefficients():
    try:
        from aisim.calibration.coefficients import Coefficients
        instance = Coefficients()
        defaults = instance.to_dict()
        coefficients = [
            {"name": name, "value": defaults.get(name)}
            for name in instance.field_names()
        ]
        return {"coefficients": coefficients}
    except Exception as exc:
        return {"coefficients": [], "error": str(exc)}


@router.get("/calibration/status")
def calibration_status(request: Request):
    duck = request.app.state.db

    def _count(table: str, col: str = "confirmed") -> int:
        try:
            row = db_execute_one(
                duck,
                f"SELECT COALESCE(SUM({col}), 0) FROM {table}",
            )
            return int(row[0]) if row else 0
        except Exception:
            return 0

    total_confirmed = _count("path_signature_counts", "confirmed")
    total_missed = _count("path_signature_counts", "missed")

    try:
        top = db_execute(
            duck,
            "SELECT path_signature, confirmed, missed, "
            "CAST(confirmed AS DOUBLE) / NULLIF(confirmed + missed, 0) AS acc "
            "FROM path_signature_counts "
            "WHERE confirmed + missed >= 10 "
            "ORDER BY acc DESC NULLS LAST LIMIT 10",
        )
        top_list = [
            {"path_signature": r[0], "confirmed": int(r[1]),
             "missed": int(r[2]), "accuracy": r[3]}
            for r in top
        ]
    except Exception:
        top_list = []

    try:
        counter_rows = db_execute_one(
            duck,
            "SELECT COUNT(*) FROM match_counters",
        )[0]
    except Exception:
        counter_rows = 0

    return {
        "total_confirmed": total_confirmed,
        "total_missed": total_missed,
        "total_surprise": 0,
        "learned_counter_rows": int(counter_rows),
        "top_path_signatures": top_list,
    }
