from aisim.engine.ecs import WorldState
from aisim.engine.state import snapshot_world, restore_world, diff_snapshots
from aisim.components.economy import Economy


def test_snapshot_captures_state():
    ws = WorldState()
    eid = ws.create_entity(Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                                   trade_balance=-500e9, debt_to_gdp=1.2))
    snap = snapshot_world(ws)
    assert snap[eid]["Economy"]["gdp"] == 25e12


def test_snapshot_is_independent():
    ws = WorldState()
    eid = ws.create_entity(Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                                   trade_balance=-500e9, debt_to_gdp=1.2))
    snap = snapshot_world(ws)
    ws.get_component(eid, Economy).gdp = 30e12
    assert snap[eid]["Economy"]["gdp"] == 25e12


def test_restore_world():
    ws = WorldState()
    eid = ws.create_entity(Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                                   trade_balance=-500e9, debt_to_gdp=1.2))
    snap = snapshot_world(ws)
    ws.get_component(eid, Economy).gdp = 30e12
    restore_world(ws, snap)
    assert ws.get_component(eid, Economy).gdp == 25e12


def test_diff_snapshots():
    snap1 = {0: {"Economy": {"gdp": 25e12, "inflation": 0.03}}}
    snap2 = {0: {"Economy": {"gdp": 24e12, "inflation": 0.03}}}
    diffs = diff_snapshots(snap1, snap2)
    assert len(diffs) == 1
    assert diffs[0]["field"] == "gdp"


def test_diff_no_changes():
    snap = {0: {"Economy": {"gdp": 25e12}}}
    diffs = diff_snapshots(snap, snap)
    assert len(diffs) == 0
