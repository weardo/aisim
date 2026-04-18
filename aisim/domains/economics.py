from __future__ import annotations

from typing import TYPE_CHECKING

from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.energy import Energy
from aisim.components.social import Social
from aisim.components.technology import Technology
from aisim.components.finance import Finance
from aisim.components.climate import Climate
from aisim.components.regulatory import Regulatory
from aisim.components.demographics import Demographics
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.transfer_functions import TRANSFER_FUNCTIONS

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore

_SANCTION_SEVERITY = {
    "light": 0.8,
    "moderate": 0.5,
    "heavy": 0.2,
}

_BASE_GROWTH_RATE = 0.02  # 2% per year


class EconomicsDomain:
    name = "economics"
    owns = [Economy]
    reads: list[type] = [Military, Energy, Social, Technology, Finance, Climate, Regulatory, Demographics]
    event_types = {
        "sanction_imposed", "trade_deal_signed", "resource_shock",
        "currency_crisis", "energy_crisis", "natural_disaster",
        "pandemic", "financial_crisis", "trade_war", "infrastructure_investment",
    }
    heartbeat_interval = 1.0

    def __init__(self) -> None:
        self._cooldowns: dict[tuple[int, str], float] = {}

    def _can_fire(self, eid: int, event_type: str, current_time: float, cooldown: float = 30.0) -> bool:
        key = (eid, event_type)
        last = self._cooldowns.get(key, -999.0)
        if current_time - last < cooldown:
            return False
        self._cooldowns[key] = current_time
        return True

    def handle_event(
        self,
        event: SimEvent,
        world: WorldState,
        graph: "GraphStore | None" = None,
    ) -> list[StateChange]:
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world, graph)
        if event.event_type == "currency_crisis":
            return self._handle_currency_crisis(event, world)
        if event.event_type == "energy_crisis":
            return self._handle_energy_crisis(event, world)
        if event.event_type == "natural_disaster":
            return self._handle_natural_disaster(event, world)
        if event.event_type == "pandemic":
            return self._handle_pandemic(event, world)
        if event.event_type == "financial_crisis":
            return self._handle_financial_crisis(event, world)
        if event.event_type == "trade_war":
            return self._handle_trade_war(event, world, graph)
        if event.event_type == "infrastructure_investment":
            return self._handle_infrastructure(event, world)
        return []

    def _handle_currency_crisis(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        econ = world.get_component(event.source, Economy)
        if econ is not None:
            old = econ.inflation
            econ.inflation += 0.05
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Economy",
                field="inflation", old_value=old, new_value=econ.inflation,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def _handle_energy_crisis(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        econ = world.get_component(event.source, Economy)
        if econ is not None:
            old = econ.inflation
            econ.inflation += 0.03
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Economy",
                field="inflation", old_value=old, new_value=econ.inflation,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def _handle_natural_disaster(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        econ = world.get_component(event.source, Economy)
        if econ is not None:
            old = econ.gdp
            damage = econ.gdp * 0.01
            econ.gdp -= damage
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Economy",
                field="gdp", old_value=old, new_value=econ.gdp,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def _handle_sanction(
        self,
        event: SimEvent,
        world: WorldState,
        graph: "GraphStore | None",
    ) -> list[StateChange]:
        changes: list[StateChange] = []
        if graph is None:
            return changes
        severity = event.payload.get("severity", "moderate")
        multiplier = _SANCTION_SEVERITY.get(severity, 0.5)
        source = event.source
        target = event.target
        if source is None or target is None:
            return changes

        # Find TRADES_WITH edges between source and target in both directions
        # and reduce their volume.
        total_lost_volume = 0.0
        for direction in [(source, target), (target, source)]:
            a, b = direction
            edges = graph.get_edges_from(a, "TRADES_WITH")
            for edge in edges:
                if edge["target_eid"] != b:
                    continue
                old_volume = float(edge["volume"])
                new_volume = old_volume * multiplier
                graph.update_edge(
                    "TRADES_WITH", a, b,
                    {"volume": new_volume, "updated_tick": event.time},
                    tick=event.time, event_id=event.event_id,
                )
                changes.append(StateChange(
                    tick=event.time, entity_id=a,
                    component="GraphStore", field="volume",
                    old_value=old_volume, new_value=new_volume,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
                total_lost_volume += (old_volume - new_volume)

        # Sanctions also reduce trade_balance for the target entity
        if total_lost_volume > 0:
            target_econ = world.get_component(target, Economy)
            if target_econ is not None:
                old_balance = target_econ.trade_balance
                target_econ.trade_balance -= total_lost_volume
                changes.append(StateChange(
                    tick=event.time, entity_id=target,
                    component="Economy", field="trade_balance",
                    old_value=old_balance, new_value=target_econ.trade_balance,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
        return changes

    def _handle_pandemic(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes = []
        gdp_shock = float(event.payload.get("gdp_shock", -0.05))
        source = event.source
        for eid, (econ,) in world.get_entities_with(Economy):
            old = econ.gdp
            if eid == source:
                econ.gdp *= (1 + gdp_shock)  # full shock to source
            else:
                econ.gdp *= (1 + gdp_shock * 0.3)  # 30% ripple to others
            if econ.gdp != old:
                changes.append(StateChange(
                    tick=event.time, entity_id=eid, component="Economy",
                    field="gdp", old_value=old, new_value=econ.gdp,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
        return changes

    def _handle_financial_crisis(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        severity_map = {"mild": -0.01, "moderate": -0.03, "severe": -0.05, "extreme": -0.10}
        severity = event.payload.get("severity", "moderate")
        shock = severity_map.get(severity, -0.03)
        eid = event.source
        econ = world.get_component(eid, Economy)
        if econ:
            old = econ.gdp
            econ.gdp *= (1 + shock)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Economy",
                field="gdp", old_value=old, new_value=econ.gdp,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def _handle_trade_war(
        self,
        event: SimEvent,
        world: WorldState,
        graph: "GraphStore | None",
    ) -> list[StateChange]:
        changes: list[StateChange] = []
        if graph is None:
            return changes
        tariff_rate = event.payload.get("tariff_rate", 0.10)
        source = event.source
        target = event.target
        if source is None or target is None:
            return changes
        factor = 1 - tariff_rate * 0.5
        # Apply to both directions of TRADES_WITH between source and target
        for a, b in [(source, target), (target, source)]:
            edges = graph.get_edges_from(a, "TRADES_WITH")
            for edge in edges:
                if edge["target_eid"] != b:
                    continue
                old_vol = float(edge["volume"])
                new_vol = old_vol * factor
                graph.update_edge(
                    "TRADES_WITH", a, b,
                    {"volume": new_vol, "updated_tick": event.time},
                    tick=event.time, event_id=event.event_id,
                )
                changes.append(StateChange(
                    tick=event.time, entity_id=a, component="GraphStore",
                    field="volume", old_value=old_vol, new_value=new_vol,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
        return changes

    def _handle_infrastructure(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        amount = float(event.payload.get("amount", 0))
        eid = event.source
        econ = world.get_component(eid, Economy)
        if econ and amount > 0:
            old = econ.gdp
            econ.gdp += amount * 0.001
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Economy",
                field="gdp", old_value=old, new_value=econ.gdp,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def update_continuous(
        self,
        world: WorldState,
        dt: float,
        graph: "GraphStore",
    ) -> list[StateChange]:
        changes: list[StateChange] = []
        daily_growth = _BASE_GROWTH_RATE / 365.0

        for eid, (econ,) in world.get_entities_with(Economy):
            old_gdp = econ.gdp
            growth = daily_growth * econ.gdp * dt

            # Trade dependency effects — normalized by upstream GDP
            # graph is a GraphCache per tick; get_upstream is O(1) after first call
            for dep in graph.get_upstream(eid):
                upstream_id = dep["upstream"]
                upstream_econ = world.get_component(upstream_id, Economy)
                if upstream_econ is None or upstream_econ.gdp == 0:
                    continue
                tf_name = dep["transfer_function"]
                tf = TRANSFER_FUNCTIONS.get(tf_name)
                if tf is None:
                    continue
                normalized_balance = upstream_econ.trade_balance / upstream_econ.gdp
                trade_effect = tf(normalized_balance, dep["weight"], dt)
                growth += trade_effect * econ.gdp

            # === CROSS-DOMAIN GDP EFFECTS ===
            cross_domain = 0.0

            # 1. Military spending drag (Dunne-Tian: -0.2pp per 1pp above 2%)
            mil = world.get_component(eid, Military)
            if mil is not None:
                excess_spending = max(mil.spending_gdp_ratio - 0.02, 0)
                cross_domain -= world.coefficients.military_gdp_drag * excess_spending * econ.gdp * dt / 365.0
                # War GDP drag (-1% per active conflict)
                if mil.active_conflicts > 0:
                    cross_domain -= world.coefficients.war_gdp_drag * mil.active_conflicts * econ.gdp * dt / 365.0

            # 2. Energy price effect on inflation (IMF: +0.3pp per 10% price rise)
            energy = world.get_component(eid, Energy)
            if energy is not None and energy.energy_price_index > 1.0:
                econ.inflation += world.coefficients.energy_inflation_pass * (energy.energy_price_index - 1.0) * dt / 365.0

            # 3. Social unrest drag (Alesina-Perotti: -2% per 1.0 unrest)
            social = world.get_component(eid, Social)
            if social is not None:
                cross_domain -= world.coefficients.unrest_gdp_drag * social.unrest_level * econ.gdp * dt / 365.0
                # Stability drag (Barro: -3% when stability < 0.5)
                if social.stability_index < 0.5:
                    cross_domain -= world.coefficients.instability_gdp_drag * (0.5 - social.stability_index) * econ.gdp * dt / 365.0

            # 4. Technology boost (Griliches: 0.15 R&D elasticity)
            tech = world.get_component(eid, Technology)
            if tech is not None:
                cross_domain += world.coefficients.tech_gdp_boost * tech.innovation_index * tech.rd_spending_gdp * econ.gdp * dt / 365.0
                # Digital infrastructure boost
                cross_domain += world.coefficients.digital_infra_boost * tech.digital_infrastructure * econ.gdp * dt / 365.0

            # 5. Interest rate drag (IS-LM: -0.4pp per 1pp real rate above 1%)
            finance = world.get_component(eid, Finance)
            if finance is not None:
                real_rate = finance.interest_rate - econ.inflation
                if real_rate > 0.01:
                    cross_domain -= world.coefficients.interest_rate_gdp_drag * (real_rate - 0.01) * econ.gdp * dt / 365.0

            # 6. Climate disaster drag (DICE: -0.5% per 1.0 risk)
            climate = world.get_component(eid, Climate)
            if climate is not None:
                cross_domain -= world.coefficients.climate_gdp_drag * climate.disaster_risk * econ.gdp * dt / 365.0

            # 7. Corruption drag (Mauro: -0.5pp when corrupt)
            reg = world.get_component(eid, Regulatory)
            if reg is not None:
                if reg.corruption_index < 0.5:
                    cross_domain -= world.coefficients.corruption_gdp_drag * (0.5 - reg.corruption_index) * econ.gdp * dt / 365.0
                # Business freedom boost
                cross_domain += world.coefficients.business_freedom_boost * reg.business_freedom * econ.gdp * dt / 365.0

            # 8. Demographics (Solow labor force + aging drag)
            demo = world.get_component(eid, Demographics)
            if demo is not None:
                cross_domain += world.coefficients.population_gdp_boost * demo.growth_rate * econ.gdp * dt / 365.0
                if demo.median_age > 40:
                    cross_domain -= world.coefficients.aging_gdp_drag * (demo.median_age - 40) * econ.gdp * dt / 365.0

            # Scale guard: max 1% GDP change per day from cross-domain effects
            max_effect = 0.01 * econ.gdp
            cross_domain = max(-max_effect, min(max_effect, cross_domain))

            growth += cross_domain

            econ.gdp = old_gdp + growth

            if econ.gdp != old_gdp:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid,
                    component="Economy", field="gdp",
                    old_value=old_gdp, new_value=econ.gdp,
                    domain=self.name, trigger="ode:gdp_growth",
                    caused_by=[],
                ))

        return changes

    def compute_cascade_effect(
        self,
        entity_eid: int,
        path: list[tuple[str, dict]],
        attenuation: float,
        event: "SimEvent",
        world: "WorldState",
    ) -> list["AttributeEffect"]:
        """Compute cascade effects for an entity reached via `path`.

        MVP: handles TRADES_WITH-only paths for sanction-like and
        trade_war-like events. Produces a negative Economy.gdp effect
        proportional to attenuation × severity. Returns [] for paths that
        don't contain TRADES_WITH or for events that aren't economic shocks.
        """
        from aisim.engine.consequence_map import AttributeEffect

        edge_types = [et for et, _ in path]
        if "TRADES_WITH" not in edge_types:
            return []

        # Only economic-shock events trigger economics cascades for now.
        shock_events = {"sanction_imposed", "trade_war", "tariff_imposed",
                        "trade_deal_signed"}
        if event.event_type not in shock_events:
            return []

        severity_map = {"light": -0.02, "moderate": -0.05, "heavy": -0.10}
        severity = event.payload.get("severity", "moderate")
        base = severity_map.get(severity, -0.05)
        if event.event_type == "trade_deal_signed":
            base = abs(base) * 0.3  # cooperation: positive, half magnitude

        depth = len(path)
        horizon = "immediate" if depth <= 1 else "medium" if depth == 2 else "long"

        econ = world.get_component(entity_eid, Economy)
        if econ is None:
            return []

        delta_gdp = base * attenuation
        return [
            AttributeEffect(
                component="Economy", field="gdp",
                delta=delta_gdp, horizon=horizon,
            ),
        ]

    def event_impact(self, event_type, source, target, world_state):
        """Phase 6: domain-specific impact enrichment for prediction matcher."""
        from aisim.evolution.impact_table import ImpactRule

        extra: list[ImpactRule] = []
        if event_type == "trade_deal_signed":
            extra.append(ImpactRule(
                component="Economy", field="trade_balance",
                direction=+1, strength=0.3, applies_to="source",
            ))
            extra.append(ImpactRule(
                component="Economy", field="trade_balance",
                direction=+1, strength=0.3, applies_to="target",
            ))
        return extra

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (econ,) in world.get_entities_with(Economy):
            if (econ.gdp < 0 or econ.unemployment > 0.25) and self._can_fire(eid, "economic_crisis", current_time):
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="economic_crisis",
                    source=eid, target=None,
                    payload={"gdp": econ.gdp, "unemployment": econ.unemployment},
                    caused_by=[],
                ))
        return events
