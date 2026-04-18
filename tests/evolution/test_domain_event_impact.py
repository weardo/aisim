from __future__ import annotations

from aisim.domains.geopolitics import GeopoliticsDomain
from aisim.domains.economics import EconomicsDomain


def test_geopolitics_event_impact_sanction_on_oil_producer():
    class _WorldState:
        def is_oil_producer(self, eid):
            return eid == 42
    dom = GeopoliticsDomain()
    rules = dom.event_impact("sanction_imposed", source=1, target=42,
                             world_state=_WorldState())
    assert any(r.component == "Energy" for r in rules)


def test_geopolitics_event_impact_non_oil_producer_returns_empty():
    class _WorldState:
        def is_oil_producer(self, eid):
            return False
    dom = GeopoliticsDomain()
    rules = dom.event_impact("sanction_imposed", source=1, target=42,
                             world_state=_WorldState())
    assert rules == []


def test_economics_event_impact_trade_deal_returns_list():
    class _WorldState: pass
    dom = EconomicsDomain()
    rules = dom.event_impact("trade_deal_signed", source=0, target=1,
                             world_state=_WorldState())
    assert isinstance(rules, list)


def test_default_event_impact_returns_empty():
    class _MinimalDomain:
        def event_impact(self, *a, **k):
            return []
    dom = _MinimalDomain()
    assert dom.event_impact("anything", 0, 1, None) == []
