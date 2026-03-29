import tempfile, os, yaml
from aisim.scenario import Scenario


def _make_temp_scenario(content: dict) -> str:
    f = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
    yaml.dump(content, f)
    f.close()
    return f.name


def test_scenario_load_basic():
    path = _make_temp_scenario({
        "name": "test", "start_date": "2026-01-01",
        "duration_ticks": 100, "base_data": "data/world_2026",
    })
    try:
        s = Scenario.load(path)
        assert s.name == "test"
        assert s.duration_ticks == 100
    finally:
        os.unlink(path)


def test_scenario_with_events():
    path = _make_temp_scenario({
        "name": "test", "start_date": "2026-01-01", "duration_ticks": 365,
        "base_data": "data/world_2026",
        "events": [{"tick": 30, "type": "sanction_imposed", "source": "usa",
                     "target": "russia", "payload": {"severity": "heavy"}}],
    })
    try:
        s = Scenario.load(path)
        assert len(s.events) == 1
        assert s.events[0]["type"] == "sanction_imposed"
    finally:
        os.unlink(path)


def test_scenario_with_overrides():
    path = _make_temp_scenario({
        "name": "test", "start_date": "2026-01-01", "duration_ticks": 100,
        "base_data": "data/world_2026",
        "overrides": {"russia": {"economy.gdp": 1.5e12}},
    })
    try:
        s = Scenario.load(path)
        assert s.overrides["russia"]["economy.gdp"] == 1.5e12
    finally:
        os.unlink(path)
