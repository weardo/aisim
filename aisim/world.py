from __future__ import annotations

import csv
import os

from aisim.calibration.coefficients import Coefficients
from aisim.analysis.anomaly import AnomalyDetector
from aisim.analysis.provenance import ProvenanceStore
from aisim.analysis.volatility import VolatilityTracker
from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.components.diplomacy import Diplomacy
from aisim.components.relationships import TradeRelationship
from aisim.data.loader import (
    load_nations, load_trade, load_alliances, load_profiles,
    load_military, load_demographics, load_technology,
    load_energy, load_climate, load_social, load_media, load_regulatory, load_finance,
    load_corporations, load_history,
)
from aisim.components.corporation import Corporation
from aisim.domains.economics import EconomicsDomain
from aisim.domains.geopolitics import GeopoliticsDomain
from aisim.domains.military import MilitaryDomain
from aisim.domains.demographics import DemographicsDomain
from aisim.domains.technology import TechnologyDomain
from aisim.domains.energy import EnergyDomain
from aisim.domains.climate import ClimateDomain
from aisim.domains.social import SocialDomain
from aisim.domains.media import MediaDomain
from aisim.domains.regulatory import RegulatoryDomain
from aisim.domains.finance import FinanceDomain
from aisim.domains.corporate import CorporateDomain
from aisim.components.military import Military
from aisim.engine.clock import SimulationClock
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.engine.event_bus import EventBus, SimEvent
from aisim.engine.graph import DependencyGraph
from aisim.engine.propagation import TickProcessor
from aisim.output import CSVRecorder
from aisim.scenario import Scenario


class World:
    """Data-driven simulation world loaded from a YAML scenario."""

    def __init__(self, scenario: Scenario, output_path: str | None = None,
                 parquet_dir: str | None = None,
                 coefficients: Coefficients | None = None) -> None:
        self.scenario = scenario
        self.registry = EntityRegistry()
        self.state = WorldState()
        if coefficients is not None:
            self.state.coefficients = coefficients
        self.clock = SimulationClock()
        self.bus = EventBus()
        self.graph = DependencyGraph()

        self.economics = EconomicsDomain()
        self.geopolitics = GeopoliticsDomain()
        self.military = MilitaryDomain()
        self.demographics = DemographicsDomain()
        self.technology = TechnologyDomain()
        self.energy = EnergyDomain()
        self.climate = ClimateDomain()
        self.social = SocialDomain()
        self.media = MediaDomain()
        self.regulatory = RegulatoryDomain()
        self.finance = FinanceDomain()
        self.corporate = CorporateDomain()
        self.domains = [
            self.economics, self.geopolitics, self.military, self.demographics, self.technology,
            self.energy, self.climate, self.social, self.media, self.regulatory, self.finance,
            self.corporate,
        ]

        self._recorder: CSVRecorder | None = None
        if output_path is not None:
            self._recorder = CSVRecorder(output_path)

        self.provenance = ProvenanceStore(memory_depth=100_000, parquet_dir=parquet_dir, flush_threshold=500)
        self.anomaly_detector = AnomalyDetector()
        self.volatility = VolatilityTracker()
        self.quiet = False

        # Track which entity names are nations (not trade/alliance entities)
        self._nation_names: list[str] = []

        self._load_data()
        self._apply_overrides()
        self._schedule_events()
        self._heartbeats_scheduled = False

        self.processor = TickProcessor(
            world=self.state, graph=self.graph,
            bus=self.bus, domains=self.domains,
        )

        from aisim.engine.rules import RuleEngine

        db_path = "data/simulation.duckdb"
        if os.path.exists(db_path):
            self.rule_engine = RuleEngine(db_path)
        else:
            self.rule_engine = None

        # Pass to processor
        self.processor.rule_engine = self.rule_engine

    @classmethod
    def from_scenario(cls, path: str, output_path: str | None = None,
                      parquet_dir: str | None = None,
                      coefficients: Coefficients | None = None) -> "World":
        scenario = Scenario.load(path)
        return cls(scenario, output_path=output_path, parquet_dir=parquet_dir,
                   coefficients=coefficients)

    @property
    def nation_names(self) -> list[str]:
        return list(self._nation_names)

    def _load_data(self) -> None:
        base = self.scenario.base_data

        tf_path = os.path.join(base, "..", "transfer_functions.yaml")
        if os.path.exists(tf_path):
            from aisim.engine.graph import load_transfer_functions_from_config
            load_transfer_functions_from_config(tf_path)

        nations_path = os.path.join(base, "nations.csv")
        load_nations(nations_path, self.registry, self.state)

        # Record nation names before loading trade/alliance entities
        with open(nations_path) as f:
            for row in csv.DictReader(f):
                self._nation_names.append(row["name"])

        trade_path = os.path.join(base, "trade.csv")
        load_trade(trade_path, self.registry, self.state)
        self._build_trade_graph(trade_path)

        alliances_path = os.path.join(base, "alliances.csv")
        load_alliances(alliances_path, self.registry, self.state)

        profiles_path = os.path.join(base, "profiles.csv")
        load_profiles(profiles_path, self.registry, self.state)

        military_path = os.path.join(base, "military.csv")
        if os.path.exists(military_path):
            load_military(military_path, self.registry, self.state)

        demographics_path = os.path.join(base, "demographics.csv")
        if os.path.exists(demographics_path):
            load_demographics(demographics_path, self.registry, self.state)

        technology_path = os.path.join(base, "technology.csv")
        if os.path.exists(technology_path):
            load_technology(technology_path, self.registry, self.state)

        corps_path = os.path.join(base, "corporations.csv")
        if os.path.exists(corps_path):
            load_corporations(corps_path, self.registry, self.state)

        shadow_path = os.path.join(base, "shadow_entities.csv")
        if os.path.exists(shadow_path):
            load_corporations(shadow_path, self.registry, self.state)

        history_path = os.path.join(base, "history.csv")
        if os.path.exists(history_path):
            load_history(history_path, self.registry, self.state)

        energy_path = os.path.join(base, "energy.csv")
        if os.path.exists(energy_path):
            load_energy(energy_path, self.registry, self.state)

        climate_path = os.path.join(base, "climate.csv")
        if os.path.exists(climate_path):
            load_climate(climate_path, self.registry, self.state)

        social_path = os.path.join(base, "social.csv")
        if os.path.exists(social_path):
            load_social(social_path, self.registry, self.state)

        media_path = os.path.join(base, "media.csv")
        if os.path.exists(media_path):
            load_media(media_path, self.registry, self.state)

        regulatory_path = os.path.join(base, "regulatory.csv")
        if os.path.exists(regulatory_path):
            load_regulatory(regulatory_path, self.registry, self.state)

        finance_path = os.path.join(base, "finance.csv")
        if os.path.exists(finance_path):
            load_finance(finance_path, self.registry, self.state)

    def _build_trade_graph(self, trade_path: str) -> None:
        with open(trade_path) as f:
            for row in csv.DictReader(f):
                a_id = self.registry.id_of(row["party_a"])
                b_id = self.registry.id_of(row["party_b"])
                # Annualize and attenuate: dependency_score is a yearly impact fraction
                # Divide by 365 (daily ticks) and further by 10 (each nation has ~10
                # trade partners, effects are additive, so individual weights must be small)
                weight = float(row["dependency_score"]) / 3650.0

                # Both directions: changes in a affect b and vice versa
                self.graph.add_dependency(
                    upstream=a_id, downstream=b_id,
                    dep_type="trade_dependency", weight=weight,
                    component_read="Economy.trade_balance",
                    component_write="Economy.gdp",
                    transfer_function="linear_dampened",
                )
                self.graph.add_dependency(
                    upstream=b_id, downstream=a_id,
                    dep_type="trade_dependency", weight=weight,
                    component_read="Economy.trade_balance",
                    component_write="Economy.gdp",
                    transfer_function="linear_dampened",
                )

    def _apply_overrides(self) -> None:
        for entity_name, fields in self.scenario.overrides.items():
            eid = self.registry.id_of(entity_name)
            for dotted_field, value in fields.items():
                component_name, field_name = dotted_field.split(".", 1)
                component_map = {
                    "economy": Economy,
                    "behavior": BehaviorProfile,
                    "diplomacy": Diplomacy,
                }
                comp_type = component_map.get(component_name.lower())
                if comp_type is None:
                    continue
                comp = self.state.get_component(eid, comp_type)
                if comp is not None:
                    setattr(comp, field_name, value)

    def _schedule_events(self) -> None:
        for event_def in self.scenario.events:
            source_id = self.registry.id_of(event_def["source"])
            raw_target = event_def.get("target")
            target_id = self.registry.id_of(raw_target) if raw_target is not None else None
            tick = float(event_def["tick"])
            event = SimEvent(
                time=tick, priority=1,
                event_type=event_def["type"],
                source=source_id, target=target_id,
                payload=event_def.get("payload", {}),
                caused_by=[],
            )
            self.clock.schedule(
                tick, priority=1,
                callback=lambda t, e=event: self._handle_scheduled_event(e),
            )

        # Load events from event database if specified
        if self.scenario.event_database and os.path.isdir(self.scenario.event_database):
            from aisim.data.events import load_event_timeline, validate_event_names

            raw_events = load_event_timeline(
                self.scenario.event_database,
                start_date=self.scenario.start_date,
            )

            # Validate names against registry
            known_names = set(self.registry._name_to_id.keys())
            resolved, unresolved = validate_event_names(raw_events, known_names)

            if unresolved:
                import warnings
                warnings.warn(f"Unresolved entity names in events: {unresolved}")

            # Schedule resolved events
            for event_def in resolved:
                source_id = self.registry.id_of(event_def["source"])
                raw_target = event_def.get("target")
                target_id = self.registry.id_of(raw_target) if raw_target else None
                tick = float(event_def["tick"])

                event = SimEvent(
                    time=tick, priority=event_def.get("priority", 1),
                    event_type=event_def["type"],
                    source=source_id, target=target_id,
                    payload=event_def.get("payload", {}),
                    caused_by=[],
                )
                self.clock.schedule(
                    event.time, priority=event.priority,
                    callback=lambda t, e=event: self._handle_scheduled_event(e),
                )

    def _schedule_heartbeats(self) -> None:
        duration = self.scenario.duration_ticks

        # Economics: daily heartbeat
        for day in range(1, duration + 1):
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.economics, t, dt=1.0),
            )

        # Geopolitics: weekly heartbeat (every 7 days)
        day = 7
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.geopolitics, t, dt=7.0),
            )
            day += 7

        # Military: weekly heartbeat (every 7 days)
        day = 7
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.military, t, dt=7.0),
            )
            day += 7

        # Demographics: monthly heartbeat (every 30 days)
        day = 30
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.demographics, t, dt=30.0),
            )
            day += 30

        # Technology: monthly heartbeat (every 30 days, offset by 15 days to spread load)
        day = 15
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.technology, t, dt=30.0),
            )
            day += 30

        # Energy: weekly heartbeat (every 7 days, offset by 3)
        day = 3
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.energy, t, dt=7.0),
            )
            day += 7

        # Climate: seasonal heartbeat (every 90 days)
        day = 90
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.climate, t, dt=90.0),
            )
            day += 90

        # Social: biweekly heartbeat (every 14 days, offset by 5)
        day = 5
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.social, t, dt=14.0),
            )
            day += 14

        # Media: biweekly heartbeat (every 14 days, offset by 12)
        day = 12
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.media, t, dt=14.0),
            )
            day += 14

        # Regulatory: monthly heartbeat (every 30 days, offset by 20)
        day = 20
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.regulatory, t, dt=30.0),
            )
            day += 30

        # Finance: weekly heartbeat (every 7 days, offset by 5)
        day = 5
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.finance, t, dt=7.0),
            )
            day += 7

        # Corporate: monthly heartbeat (every 30 days, offset by 25)
        day = 25
        while day <= duration:
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(
                    self.corporate, t, dt=30.0),
            )
            day += 30

    def _record_analysis(self, changes, current_time: float) -> None:
        self.provenance.record_many(changes)
        for c in changes:
            if isinstance(c.old_value, (int, float)) and isinstance(c.new_value, (int, float)):
                self.anomaly_detector.record_delta(c.entity_id, c.field, c.new_value - c.old_value)
                self.volatility.record_change(c.entity_id, current_time)
        self.volatility.update(current_time)

    def _handle_scheduled_event(self, event: SimEvent) -> None:
        changes = self.processor.process_tick(event, current_time=event.time)
        if self._recorder is not None:
            self._recorder.record_many(changes)
        self._record_analysis(changes, event.time)
        if not self.quiet:
            self._print_changes(event.time, changes, event=event)

    def _handle_heartbeat(self, domain, current_time: float, dt: float) -> None:
        last = self.processor.last_solved_at(domain.name)
        if last is not None and last >= current_time:
            return
        changes = self.processor.process_heartbeat(domain, current_time, dt)
        if self._recorder is not None:
            self._recorder.record_many(changes)
        self._record_analysis(changes, current_time)
        if changes and not self.quiet:
            self._print_changes(current_time, changes)

    def _print_changes(self, time: float, changes, event: SimEvent | None = None) -> None:
        if event:
            source_name = self.registry.name_of(event.source)
            target_name = (self.registry.name_of(event.target)
                           if event.target is not None else "global")
            print(f"\n[Day {time:.0f}] EVENT: {event.event_type} | "
                  f"{source_name} -> {target_name}")
            print(f"  Payload: {event.payload}")

        for c in changes:
            try:
                entity_name = self.registry.name_of(c.entity_id)
            except KeyError:
                entity_name = str(c.entity_id)
            if isinstance(c.old_value, float) and isinstance(c.new_value, float):
                delta = c.new_value - c.old_value
                direction = "+" if delta > 0 else ""
                if abs(c.old_value) > 1e6:
                    print(f"  {entity_name}.{c.component}.{c.field}: "
                          f"{c.old_value:.2e} -> {c.new_value:.2e} "
                          f"({direction}{delta:.2e}) [{c.trigger}]")
                else:
                    print(f"  {entity_name}.{c.component}.{c.field}: "
                          f"{c.old_value:.4f} -> {c.new_value:.4f} "
                          f"({direction}{delta:.4f}) [{c.trigger}]")
            else:
                print(f"  {entity_name}.{c.component}.{c.field}: "
                      f"{c.old_value} -> {c.new_value} [{c.trigger}]")

    def run(self) -> None:
        if not self._heartbeats_scheduled:
            self._schedule_heartbeats()
            self._heartbeats_scheduled = True
        self.clock.advance_to(float(self.scenario.duration_ticks))
        if self._recorder is not None:
            self._recorder.close()

    def run_to(self, tick: float) -> None:
        """Run simulation up to a specific tick (for mid-point calibration).

        Can be called multiple times with increasing ticks.
        Do not mix with run() — they are mutually exclusive.
        """
        if not self._heartbeats_scheduled:
            self._schedule_heartbeats()
            self._heartbeats_scheduled = True
        self.clock.advance_to(tick)

    def cleanup(self) -> None:
        """Clean up resources. Call after extracting results from calibration runs."""
        self.close()
        # Clean up esper world context to prevent memory leaks
        try:
            import esper
            esper.switch_world(self.state._world_name)
            esper._entities.clear()
        except Exception:
            pass

    def close(self) -> None:
        self.provenance.close()
