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


def test_scenario_parses_fork_from_and_base_branch():
    import tempfile
    from aisim.scenario import Scenario

    yaml_body = """
name: "forked-scenario"
start_date: "2026-01-01"
duration_ticks: 200
base_data: "data/world_2026"
fork_from: 100.0
base_branch: "a5c3-uuid"
events:
  - tick: 101
    type: diplomatic_intervention
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False,
    ) as f:
        f.write(yaml_body)
        path = f.name

    scn = Scenario.load(path)
    assert scn.fork_from == 100.0
    assert scn.base_branch == "a5c3-uuid"
    assert len(scn.events) == 1


def test_scenario_without_fork_fields_defaults_to_none():
    import tempfile
    from aisim.scenario import Scenario

    yaml_body = """
name: "plain"
start_date: "2026-01-01"
duration_ticks: 100
base_data: "data/world_2026"
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False,
    ) as f:
        f.write(yaml_body)
        path = f.name

    scn = Scenario.load(path)
    assert scn.fork_from is None
    assert scn.base_branch is None


def test_scenario_parses_event_archive_and_date_range():
    import tempfile
    from aisim.scenario import Scenario

    yaml_body = """
name: "phase6 replay"
start_date: "2026-01-01"
duration_ticks: 90
base_data: "data/world_2026"
event_archive: "data/gdelt/archive"
date_range: ["2026-01-01", "2026-03-31"]
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False,
    ) as f:
        f.write(yaml_body)
        path = f.name

    scn = Scenario.load(path)
    assert scn.event_archive == "data/gdelt/archive"
    assert scn.date_range == ["2026-01-01", "2026-03-31"]


def test_scenario_event_archive_defaults_to_none():
    import tempfile
    from aisim.scenario import Scenario

    yaml_body = """
name: "plain"
start_date: "2026-01-01"
duration_ticks: 100
base_data: "data/world_2026"
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False,
    ) as f:
        f.write(yaml_body)
        path = f.name

    scn = Scenario.load(path)
    assert scn.event_archive is None
    assert scn.date_range is None
