from __future__ import annotations

from pathlib import Path

import yaml
from fastapi import APIRouter, HTTPException, Request

from aisim.api_server.db import db_execute, db_execute_one
from aisim.api_server.schemas import SaveScenarioRequest


router = APIRouter()

# Project root: aisim package's parent directory.
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_SCENARIOS_DIR = _PROJECT_ROOT / "scenarios"
_DATA_DIR = _PROJECT_ROOT / "data"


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


@router.get("/base-data")
def list_base_data():
    """List available world base-data directories."""
    if not _DATA_DIR.is_dir():
        return {"base_data": []}
    results = []
    for entry in sorted(_DATA_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith((".", "_")) or entry.name == "gdelt":
            continue
        # A valid base_data dir must have at least one data file (yaml or csv).
        has_data = any(entry.glob("*.yaml")) or any(entry.glob("*.csv"))
        if not has_data:
            continue
        entity_count = None
        try:
            entities_file = entry / "entities.yaml"
            if entities_file.exists():
                with open(entities_file) as f:
                    ents = yaml.safe_load(f) or []
                entity_count = len(ents) if isinstance(ents, list) else len(ents.keys())
        except Exception:
            pass
        results.append({
            "path": str(entry.relative_to(_PROJECT_ROOT)),
            "name": entry.name,
            "description": f"World state: {entry.name}",
            "has_gdelt": (_DATA_DIR / "gdelt").is_dir(),
            "entity_count": entity_count,
        })
    return {"base_data": results}


def _event_to_yaml_min(e):
    out = {"tick": e.tick, "type": e.type}
    if e.source:
        out["source"] = e.source
    if e.target:
        out["target"] = e.target
    if e.payload:
        out["payload"] = e.payload
    return out


@router.post("/scenario", status_code=201)
def save_scenario(req: SaveScenarioRequest):
    """Save a composed session config as a reusable scenario YAML."""
    _SCENARIOS_DIR.mkdir(exist_ok=True)
    target = _SCENARIOS_DIR / req.filename
    if target.exists():
        raise HTTPException(
            status_code=409,
            detail=f"scenario {req.filename} already exists",
        )

    scenario_dict = {
        "name": req.name or req.filename.rsplit(".", 1)[0],
        "start_date": req.gdelt_range.start if req.gdelt_range else "2026-01-01",
        "duration_ticks": req.duration_ticks,
        "base_data": req.base_data,
        "events": [_event_to_yaml_min(e) for e in req.events],
    }
    if req.gdelt_range:
        scenario_dict["event_database"] = (
            f"data/gdelt/{req.gdelt_range.start}_{req.gdelt_range.end}"
        )

    try:
        with open(target, "w") as f:
            yaml.safe_dump(scenario_dict, f, sort_keys=False)
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to write scenario file: {exc}",
        ) from exc

    return {"path": f"scenarios/{req.filename}", "name": target.stem}
