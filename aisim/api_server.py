"""AISim REST API server for dashboard consumption.

Run: uvicorn aisim.api_server:app --reload --port 8000
"""

from __future__ import annotations

import os
import json
from typing import Any
from collections import defaultdict

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="AISim API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cache simulation results in memory
_sim_cache: dict[str, Any] = {}


def _get_nation_list():
    import csv
    with open("data/world_2026/nations.csv") as f:
        return [row["name"] for row in csv.DictReader(f)]


def _get_scenarios():
    import glob
    return [os.path.basename(f).replace(".yaml", "")
            for f in sorted(glob.glob("scenarios/*.yaml"))]


def _run_simulation(scenario: str, ticks: int):
    """Run simulation and capture time-series for all nations."""
    from aisim.world import World
    from aisim.components.economy import Economy
    from aisim.components.social import Social
    from aisim.components.military import Military
    from aisim.components.finance import Finance
    from aisim.components.demographics import Demographics
    from aisim.components.energy import Energy
    from aisim.components.technology import Technology
    from aisim.components.climate import Climate
    from aisim.components.regulatory import Regulatory
    from aisim.components.media import Media
    from aisim.components.diplomacy import Diplomacy

    world = World.from_scenario(f"scenarios/{scenario}.yaml")
    world.quiet = True
    world.scenario.duration_ticks = ticks

    nation_ids = {name: world.registry.id_of(name) for name in world.nation_names}

    series = defaultdict(lambda: defaultdict(list))
    time_points = []

    def snapshot(t):
        time_points.append(t)
        for name, eid in nation_ids.items():
            econ = world.state.get_component(eid, Economy)
            if econ:
                series[name]["gdp"].append(econ.gdp)
                series[name]["inflation"].append(econ.inflation)
                series[name]["unemployment"].append(econ.unemployment)
                series[name]["trade_balance"].append(econ.trade_balance)

            social = world.state.get_component(eid, Social)
            if social:
                series[name]["stability"].append(social.stability_index)
                series[name]["unrest"].append(social.unrest_level)
                series[name]["public_trust"].append(social.public_trust)

            mil = world.state.get_component(eid, Military)
            if mil:
                series[name]["military_strength"].append(mil.strength)
                series[name]["military_readiness"].append(mil.readiness)

            fin = world.state.get_component(eid, Finance)
            if fin:
                series[name]["interest_rate"].append(fin.interest_rate)
                series[name]["exchange_rate"].append(fin.exchange_rate_index)
                series[name]["stock_market"].append(fin.stock_market_index)

            demo = world.state.get_component(eid, Demographics)
            if demo:
                series[name]["population"].append(demo.population)

            tech = world.state.get_component(eid, Technology)
            if tech:
                series[name]["innovation"].append(tech.innovation_index)

            energy = world.state.get_component(eid, Energy)
            if energy:
                series[name]["energy_price"].append(energy.energy_price_index)
                series[name]["renewable_share"].append(energy.renewable_share)

    snapshot(0.0)
    interval = max(1, ticks // 200)
    for day in range(interval, ticks + 1, interval):
        world.clock.advance_to(float(day))
        snapshot(float(day))
    if time_points[-1] < ticks:
        world.clock.advance_to(float(ticks))
        snapshot(float(ticks))

    return {
        "time": time_points,
        "series": dict(series),
        "nations": list(nation_ids.keys()),
        "scenario": scenario,
        "ticks": ticks,
    }


@app.get("/api/scenarios")
def list_scenarios():
    return {"scenarios": _get_scenarios()}


@app.get("/api/nations")
def list_nations():
    return {"nations": _get_nation_list()}


@app.post("/api/simulate")
def simulate(scenario: str = "sanctions_cascade", ticks: int = 365):
    cache_key = f"{scenario}:{ticks}"
    if cache_key not in _sim_cache:
        _sim_cache[cache_key] = _run_simulation(scenario, ticks)
    return _sim_cache[cache_key]


@app.get("/api/simulate/{scenario}")
def simulate_get(scenario: str, ticks: int = Query(default=365)):
    cache_key = f"{scenario}:{ticks}"
    if cache_key not in _sim_cache:
        _sim_cache[cache_key] = _run_simulation(scenario, ticks)
    return _sim_cache[cache_key]


@app.get("/api/rules")
def list_rules():
    """List all database rules."""
    import duckdb
    db_path = "data/simulation.duckdb"
    if not os.path.exists(db_path):
        return {"rules": [], "event_rules": [], "threshold_rules": []}

    con = duckdb.connect(db_path, read_only=True)

    rules = []
    for row in con.execute("SELECT * FROM rules ORDER BY execution_order, id").fetchall():
        cols = [d[0] for d in con.execute("SELECT * FROM rules LIMIT 0").description]
        rules.append(dict(zip(cols, row)))

    event_rules = []
    for row in con.execute("SELECT * FROM event_rules ORDER BY id").fetchall():
        cols = [d[0] for d in con.execute("SELECT * FROM event_rules LIMIT 0").description]
        event_rules.append(dict(zip(cols, row)))

    threshold_rules = []
    for row in con.execute("SELECT * FROM threshold_rules ORDER BY id").fetchall():
        cols = [d[0] for d in con.execute("SELECT * FROM threshold_rules LIMIT 0").description]
        threshold_rules.append(dict(zip(cols, row)))

    con.close()

    return {
        "rules": rules,
        "event_rules": event_rules,
        "threshold_rules": threshold_rules,
    }


@app.get("/api/coefficients")
def list_coefficients():
    """List all coefficients."""
    import duckdb
    db_path = "data/simulation.duckdb"
    if not os.path.exists(db_path):
        return {"coefficients": []}

    con = duckdb.connect(db_path, read_only=True)
    cols = [d[0] for d in con.execute("SELECT * FROM coefficients LIMIT 0").description]
    rows = con.execute("SELECT * FROM coefficients ORDER BY name").fetchall()
    con.close()

    return {"coefficients": [dict(zip(cols, row)) for row in rows]}


@app.post("/api/cache/clear")
def clear_cache():
    _sim_cache.clear()
    return {"status": "cleared"}
