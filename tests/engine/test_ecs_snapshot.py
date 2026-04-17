from __future__ import annotations

import os
import tempfile

import pytest

from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.engine.ecs import WorldState
from aisim.engine.ecs_snapshot import load, write


def _make_state(name: str) -> WorldState:
    state = WorldState(name)
    eid_a = state.create_entity()
    state.add_component(
        eid_a,
        Economy(gdp=1000.0, inflation=0.02, unemployment=0.05,
                trade_balance=0.0, debt_to_gdp=0.5),
    )
    state.add_component(
        eid_a,
        Military(strength=0.8, readiness=0.9, spending_gdp_ratio=0.03,
                 active_conflicts=0, nuclear_capable=True),
    )
    eid_b = state.create_entity()
    state.add_component(
        eid_b,
        Economy(gdp=500.0, inflation=0.03, unemployment=0.07,
                trade_balance=0.0, debt_to_gdp=0.8),
    )
    return state


def test_roundtrip_preserves_scalar_fields():
    src = _make_state("ecs_snap_src")
    with tempfile.TemporaryDirectory(prefix="aisim_ecs_snap_") as tmp:
        path = os.path.join(tmp, "components_tick_0.parquet")
        write(src, path, tick=0.0)

        dst = WorldState("ecs_snap_dst")
        # Entities must exist before load (load hydrates components, not entities)
        for _ in range(2):
            dst.create_entity()
        load(path, dst)

        src_a = src.get_component(1, Economy)
        dst_a = dst.get_component(1, Economy)
        assert src_a.gdp == dst_a.gdp
        assert src_a.inflation == dst_a.inflation

        src_mil = src.get_component(1, Military)
        dst_mil = dst.get_component(1, Military)
        assert src_mil.strength == dst_mil.strength
        assert src_mil.nuclear_capable is True
        assert dst_mil.nuclear_capable is True


def test_typed_value_columns_routed_correctly():
    import pyarrow.parquet as pq

    state = WorldState("ecs_snap_typed")
    eid = state.create_entity()
    state.add_component(
        eid,
        Military(strength=0.7, readiness=0.9, spending_gdp_ratio=0.03,
                 active_conflicts=0, nuclear_capable=False),
    )

    with tempfile.TemporaryDirectory(prefix="aisim_ecs_snap_") as tmp:
        path = os.path.join(tmp, "components_tick_0.parquet")
        write(state, path, tick=0.0)

        table = pq.read_table(path).to_pylist()
        by_field = {r["field"]: r for r in table if r["component"] == "Military"}
        assert by_field["strength"]["value_num"] == 0.7
        assert by_field["strength"]["value_str"] is None
        assert by_field["strength"]["value_bool"] is None
        assert by_field["nuclear_capable"]["value_bool"] is False
        assert by_field["nuclear_capable"]["value_num"] is None
        assert by_field["nuclear_capable"]["value_str"] is None


def test_unknown_component_skipped_with_warning():
    import pyarrow as pa
    import pyarrow.parquet as pq

    with tempfile.TemporaryDirectory(prefix="aisim_ecs_snap_") as tmp:
        path = os.path.join(tmp, "components_tick_0.parquet")
        # Craft a Parquet with an unknown component name
        table = pa.table({
            "eid": [0],
            "component": ["NotAComponentType"],
            "field": ["ghost"],
            "value_num": [42.0],
            "value_str": [None],
            "value_bool": [None],
            "tick": [0.0],
        })
        pq.write_table(table, path)

        state = WorldState("ecs_snap_unknown")
        state.create_entity()
        with pytest.warns(UserWarning, match="unknown component"):
            load(path, state)


def test_dict_and_list_fields_skipped_with_warning():
    from aisim.components.history import HistoricalContext

    state = WorldState("ecs_snap_nonscalar")
    eid = state.create_entity()
    # HistoricalContext has dict fields — should be skipped
    state.add_component(eid, HistoricalContext(grievances={"x": 0.5}))

    with tempfile.TemporaryDirectory(prefix="aisim_ecs_snap_") as tmp:
        path = os.path.join(tmp, "components_tick_0.parquet")
        with pytest.warns(UserWarning, match="skipping non-scalar"):
            write(state, path, tick=0.0)
        # File exists but has no rows for the dict fields
        import pyarrow.parquet as pq
        table = pq.read_table(path).to_pylist()
        hist_rows = [r for r in table if r["component"] == "HistoricalContext"]
        assert all(r["field"] != "grievances" for r in hist_rows)
        assert all(r["field"] != "cultural_ties" for r in hist_rows)
