from __future__ import annotations

from aisim.components.economy import Economy
from aisim.components.relationships import TradeRelationship
from aisim.domains.economics import EconomicsDomain
from aisim.engine.clock import SimulationClock
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.engine.event_bus import EventBus, SimEvent
from aisim.engine.graph import DependencyGraph
from aisim.engine.propagation import TickProcessor


class World:
    """Top-level simulation setup and run loop for V0.1."""

    def __init__(self) -> None:
        self.registry = EntityRegistry()
        self.state = WorldState()
        self.clock = SimulationClock()
        self.bus = EventBus()
        self.graph = DependencyGraph()
        self.economics = EconomicsDomain()
        self.domains = [self.economics]

        self._setup_entities()
        self._setup_dependencies()
        self._setup_events()

        self.processor = TickProcessor(
            world=self.state, graph=self.graph,
            bus=self.bus, domains=self.domains,
        )

    def _setup_entities(self) -> None:
        usa_id = self.registry.register("usa")
        self.state.create_entity(
            Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                    trade_balance=-500e9, debt_to_gdp=1.2),
            entity_id=usa_id,
        )

        russia_id = self.registry.register("russia")
        self.state.create_entity(
            Economy(gdp=1.9e12, inflation=0.06, unemployment=0.05,
                    trade_balance=100e9, debt_to_gdp=0.2),
            entity_id=russia_id,
        )

        trade_id = self.registry.register("usa_russia_trade")
        self.state.create_entity(
            TradeRelationship(parties=[usa_id, russia_id], volume=30e9,
                              tariff_rate=0.05, dependency_score=0.01),
            entity_id=trade_id,
        )

    def _setup_dependencies(self) -> None:
        usa = self.registry.id_of("usa")
        russia = self.registry.id_of("russia")

        self.graph.add_dependency(
            upstream=russia, downstream=usa,
            dep_type="trade_dependency", weight=0.002,
            component_read="Economy.trade_balance",
            component_write="Economy.gdp",
            transfer_function="proportional",
        )
        self.graph.add_dependency(
            upstream=usa, downstream=russia,
            dep_type="trade_dependency", weight=0.05,
            component_read="Economy.trade_balance",
            component_write="Economy.gdp",
            transfer_function="proportional",
        )

    def _setup_events(self) -> None:
        usa = self.registry.id_of("usa")
        russia = self.registry.id_of("russia")

        sanction = SimEvent(
            time=30.0, priority=1, event_type="sanction_imposed",
            source=usa, target=russia,
            payload={"severity": "heavy", "sectors": ["energy", "finance"]},
            caused_by=[],
        )

        self.clock.schedule(
            sanction.time, priority=sanction.priority,
            callback=lambda t: self._handle_scheduled_event(sanction),
        )

        for day in range(1, 366):
            self.clock.schedule(
                float(day), priority=2,
                callback=lambda t, d=day: self._handle_heartbeat(self.economics, t, dt=1.0),
            )

    def _handle_scheduled_event(self, event: SimEvent) -> None:
        changes = self.processor.process_tick(event, current_time=event.time)
        self._print_changes(event.time, changes, event=event)

    def _handle_heartbeat(self, domain, current_time: float, dt: float) -> None:
        last = self.processor.last_solved_at(domain.name)
        if last is not None and last >= current_time:
            return
        changes = self.processor.process_heartbeat(domain, current_time, dt)
        if changes:
            self._print_changes(current_time, changes)

    def _print_changes(self, time: float, changes, event: SimEvent | None = None) -> None:
        if event:
            source_name = self.registry.name_of(event.source)
            target_name = self.registry.name_of(event.target) if event.target is not None else "global"
            print(f"\n[Day {time:.0f}] EVENT: {event.event_type} | {source_name} -> {target_name}")
            print(f"  Payload: {event.payload}")

        for c in changes:
            entity_name = self.registry.name_of(c.entity_id)
            if isinstance(c.old_value, float) and isinstance(c.new_value, float):
                delta = c.new_value - c.old_value
                direction = "+" if delta > 0 else ""
                if abs(c.old_value) > 1e6:
                    print(f"  {entity_name}.{c.component}.{c.field}: "
                          f"{c.old_value:.2e} -> {c.new_value:.2e} ({direction}{delta:.2e}) "
                          f"[{c.trigger}]")
                else:
                    print(f"  {entity_name}.{c.component}.{c.field}: "
                          f"{c.old_value:.4f} -> {c.new_value:.4f} ({direction}{delta:.4f}) "
                          f"[{c.trigger}]")
            else:
                print(f"  {entity_name}.{c.component}.{c.field}: "
                      f"{c.old_value} -> {c.new_value} [{c.trigger}]")

    def run(self, ticks: int = 365) -> None:
        self.clock.advance_to(float(ticks))
