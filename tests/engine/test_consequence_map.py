from __future__ import annotations

import pytest

from aisim.engine.consequence_map import (
    AttributeEffect,
    Consequence,
    ConsequenceMap,
    Mutation,
    TriggeredEvent,
)


def test_attribute_effect_is_dataclass():
    e = AttributeEffect(
        component="Economy", field="gdp",
        delta=-0.03, horizon="medium",
    )
    assert e.component == "Economy"
    assert e.delta == pytest.approx(-0.03)


def test_consequence_map_classify_magnitude():
    m = ConsequenceMap(event_id=1, event_type="t", source="usa",
                       target="china", tick=30.0)
    m.add_consequence(Consequence(
        entity_eid=1, entity_name="usa", component="Economy", field="gdp",
        impact=-0.15, direction="decrease", horizon="immediate",
        confidence=0.9, hop_depth=0, path=[], domains_involved=["economics"],
    ))
    m.add_consequence(Consequence(
        entity_eid=2, entity_name="china", component="Economy", field="gdp",
        impact=-0.05, direction="decrease", horizon="medium",
        confidence=0.5, hop_depth=1, path=[], domains_involved=["economics"],
    ))
    m.add_consequence(Consequence(
        entity_eid=3, entity_name="russia", component="Social",
        field="stability_index", impact=0.01, direction="increase",
        horizon="long", confidence=0.25, hop_depth=2, path=[],
        domains_involved=["social"],
    ))
    s = m.summary()
    assert s["total_entities_affected"] == 3
    assert s["by_horizon"] == {"immediate": 1, "medium": 1, "long": 1}
    # Major: >0.10, Moderate: >0.03 and <=0.10, Minor: <=0.03
    assert s["by_magnitude"] == {"major": 1, "moderate": 1, "minor": 1}
    assert s["by_domain"] == {"economics": 2, "social": 1}
    # most_affected sorted by abs(impact) descending
    assert s["most_affected"][0]["entity_name"] == "usa"
    assert s["most_affected"][0]["impact"] == pytest.approx(-0.15)


def test_consequence_map_empty_summary():
    m = ConsequenceMap(event_id=0, event_type="t", source="x",
                       target=None, tick=0.0)
    s = m.summary()
    assert s["total_entities_affected"] == 0
    assert s["by_horizon"] == {"immediate": 0, "medium": 0, "long": 0}
    assert s["by_magnitude"] == {"major": 0, "moderate": 0, "minor": 0}
    assert s["by_domain"] == {}
    assert s["most_affected"] == []


def test_consequence_map_mutations_and_triggered():
    m = ConsequenceMap(event_id=1, event_type="t", source="x",
                       target=None, tick=0.0)
    m.add_mutation(Mutation(
        edge_type="TRADES_WITH", source_eid=1, target_eid=2,
        field="volume", old_value=500.0, new_value=380.0,
    ))
    m.add_triggered(TriggeredEvent(
        event_type="supply_chain_disruption",
        source_eid=2, target_eid=None,
        delay_ticks=5.0, probability=0.7, mechanism="cascade",
        payload={"sector": "tech"},
    ))
    assert len(m.structural_mutations) == 1
    assert len(m.triggered_events) == 1
    assert m.structural_mutations[0].new_value == 380.0
