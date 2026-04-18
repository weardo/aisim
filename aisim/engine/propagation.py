from __future__ import annotations

from aisim.components.economy import Economy, ECONOMY_BOUNDS
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import EventBus, SimEvent, StateChange
from aisim.engine.graph_store import GraphStore
from aisim.engine.graph_cache import GraphCache
from aisim.domains.base import Domain

_BOUNDS_REGISTRY: dict[type, dict[str, tuple[float, float]]] = {}


def register_bounds(component_type: type, bounds: dict[str, tuple[float, float]]) -> None:
    _BOUNDS_REGISTRY[component_type] = bounds


register_bounds(Economy, ECONOMY_BOUNDS)

from aisim.components.behavior import BehaviorProfile, BEHAVIOR_BOUNDS
register_bounds(BehaviorProfile, BEHAVIOR_BOUNDS)

from aisim.components.military import Military, MILITARY_BOUNDS
register_bounds(Military, MILITARY_BOUNDS)

from aisim.components.demographics import Demographics, DEMOGRAPHICS_BOUNDS
register_bounds(Demographics, DEMOGRAPHICS_BOUNDS)

from aisim.components.technology import Technology, TECHNOLOGY_BOUNDS
register_bounds(Technology, TECHNOLOGY_BOUNDS)

from aisim.components.energy import Energy, ENERGY_BOUNDS
register_bounds(Energy, ENERGY_BOUNDS)

from aisim.components.climate import Climate, CLIMATE_BOUNDS
register_bounds(Climate, CLIMATE_BOUNDS)

from aisim.components.social import Social, SOCIAL_BOUNDS
register_bounds(Social, SOCIAL_BOUNDS)

from aisim.components.media import Media, MEDIA_BOUNDS
register_bounds(Media, MEDIA_BOUNDS)

from aisim.components.regulatory import Regulatory, REGULATORY_BOUNDS
register_bounds(Regulatory, REGULATORY_BOUNDS)

from aisim.components.finance import Finance, FINANCE_BOUNDS
register_bounds(Finance, FINANCE_BOUNDS)


class TickProcessor:
    """Orchestrates the 3-phase tick: discrete -> continuous -> resolution."""

    def __init__(
        self,
        world: WorldState,
        graph: GraphStore,
        bus: EventBus,
        domains: list[Domain],
        consequence_engine=None,  # ConsequenceEngine | None
        structural_mutator=None,  # StructuralMutator | None
    ) -> None:
        self.world = world
        self.graph = graph
        self.bus = bus
        self.domains = domains
        self._last_solved: dict[int, float] = {}
        self._last_domain_solve: dict[str, float] = {}
        self.rule_engine = None  # set by World after creation
        self._last_rules_tick: float = -1.0  # prevents duplicate rule runs per time step
        self.consequence_engine = consequence_engine
        self._structural_mutator = structural_mutator

    def process_tick(self, event: SimEvent, current_time: float) -> list[StateChange]:
        all_changes: list[StateChange] = []

        # Fresh per-tick read-through cache over self.graph. Domains see this
        # instead of the underlying GraphStore, so bulk queries are memoized
        # for the duration of this tick (avoids N+1 Kuzu queries per tick).
        graph_view = GraphCache(self.graph)

        # Phase 1: DISCRETE
        for domain in self.domains:
            if event.event_type in self._get_subscriptions(domain):
                changes = self._dispatch_handle_event(domain, event, graph_view)
                for c in changes:
                    c.tick = current_time
                all_changes.extend(changes)

        if self.rule_engine:
            rule_event_changes = self.rule_engine.process_event(event, self.world)
            for c in rule_event_changes:
                c.tick = current_time
            all_changes.extend(rule_event_changes)

        # Phase 2: CONTINUOUS
        affected_entities = set()
        for change in all_changes:
            for dep in graph_view.get_affected(change.entity_id):
                affected_entities.add(dep["downstream"])

        for domain in self.domains:
            dt = self._get_dt(current_time, affected_entities)
            continuous_changes = domain.update_continuous(self.world, dt=dt, graph=graph_view)
            for c in continuous_changes:
                c.tick = current_time
            all_changes.extend(continuous_changes)

        # Phase 2b: Rule engine continuous rules
        if self.rule_engine:
            self._last_rules_tick = current_time
            rule_changes = self.rule_engine.process_continuous_rules(
                self.world, dt=self._get_dt(current_time, affected_entities),
                current_time=current_time)
            all_changes.extend(rule_changes)

        # Phase 3: RESOLUTION
        all_changes.extend(self._enforce_all_bounds(current_time))

        for domain in self.domains:
            new_events = self._dispatch_check_thresholds(domain, current_time, graph_view)
            for evt in new_events:
                evt.time = current_time + 1.0
                self.bus.publish(evt)

        if self.rule_engine:
            rule_events = self.rule_engine.check_thresholds(self.world, current_time)
            for evt in rule_events:
                evt.time = current_time + 1.0
                self.bus.publish(evt)

        for domain in self.domains:
            self._update_last_solved(current_time, domain_name=domain.name)
        return all_changes

    def process_heartbeat(self, domain: Domain, current_time: float, dt: float) -> list[StateChange]:
        # Fresh per-heartbeat cache — one heartbeat = one continuous update for
        # a single domain. Cache is scoped to this heartbeat only.
        graph_view = GraphCache(self.graph)
        changes = domain.update_continuous(self.world, dt=dt, graph=graph_view)
        for c in changes:
            c.tick = current_time

        # Phase 2b: Rule engine continuous rules (once per time step, not per domain)
        if self.rule_engine and current_time != self._last_rules_tick:
            self._last_rules_tick = current_time
            rule_changes = self.rule_engine.process_continuous_rules(
                self.world, dt=dt, current_time=current_time)
            changes.extend(rule_changes)

        changes.extend(self._enforce_all_bounds(current_time))

        new_events = self._dispatch_check_thresholds(domain, current_time, graph_view)
        for evt in new_events:
            evt.time = current_time + domain.heartbeat_interval
            self.bus.publish(evt)

        if self.rule_engine:
            rule_events = self.rule_engine.check_thresholds(self.world, current_time)
            for evt in rule_events:
                evt.time = current_time + 1.0
                self.bus.publish(evt)

        self._update_last_solved(current_time, domain_name=domain.name)
        return changes

    def process_event(
        self,
        event: SimEvent,
        graph_view,          # GraphCache
        dispatcher,          # ScheduledEventDispatcher
        current_time: float,
    ) -> list[StateChange]:
        """Dispatch a single event.

        Routes by `event.origin`:
          - "scheduled" events go through ScheduledEventDispatcher, which
            calls the relevant domain's update_continuous.
          - All other origins go through the existing handle_event path
            on all subscribed domains.

        After dispatch:
          - DuckDB continuous rules are evaluated (once per tick — deduped
            via self._last_rules_tick).
          - Bounds are enforced on all registered component types.
          - Domain check_thresholds is called to emit triggered events.
            Triggered events are NOT enqueued here — the caller (World) is
            responsible for re-enqueueing them into the EventStream.

        Returns the list of StateChanges produced by dispatch + bounds.
        """
        all_changes: list[StateChange] = []

        if event.origin == "scheduled":
            all_changes.extend(dispatcher.handle(event, self.world, graph_view))
        else:
            for domain in self.domains:
                if event.event_type in self._get_subscriptions(domain):
                    changes = self._dispatch_handle_event(domain, event, graph_view)
                    for c in changes:
                        c.tick = current_time
                    all_changes.extend(changes)
            if self.rule_engine:
                rule_event_changes = self.rule_engine.process_event(event, self.world)
                for c in rule_event_changes:
                    c.tick = current_time
                all_changes.extend(rule_event_changes)

            if event.origin == "gdelt" and self._structural_mutator is not None:
                try:
                    struct_changes = self._structural_mutator.apply(
                        event=event,
                        graph=graph_view,
                        world_state=self.world,
                        tick=event.time,
                        event_id=event.event_id or 0,
                    )
                    for c in struct_changes:
                        c.tick = current_time
                    all_changes.extend(struct_changes)
                except Exception:
                    pass  # don't block the tick on a mutator failure

        # Phase 3: cascade discovery for non-scheduled events.
        # Requires event.event_id to be set (World persists the Event node
        # before calling process_event for non-scheduled events).
        if (
            self.consequence_engine is not None
            and event.origin != "scheduled"
            and event.event_id is not None
        ):
            cmap = self.consequence_engine.process(
                event=event, graph=graph_view, world=self.world,
            )
            from aisim.engine.event_bus import StateChange
            for c in cmap.consequences:
                all_changes.append(StateChange(
                    tick=current_time,
                    entity_id=c.entity_eid,
                    component=c.component,
                    field=c.field,
                    old_value=None,
                    new_value=c.impact,
                    domain=",".join(c.domains_involved),
                    trigger=f"cascade:depth={c.hop_depth}:conf={c.confidence:.2f}",
                    caused_by=[str(event.event_id)],
                ))

        # DuckDB continuous rules — run at most once per tick
        if self.rule_engine and current_time != self._last_rules_tick:
            self._last_rules_tick = current_time
            rule_changes = self.rule_engine.process_continuous_rules(
                self.world, dt=1.0, current_time=current_time,
            )
            for c in rule_changes:
                c.tick = current_time
            all_changes.extend(rule_changes)

        # Bounds enforcement
        all_changes.extend(self._enforce_all_bounds(current_time))

        # Threshold events — collect but don't enqueue; caller (World)
        # inserts them into the EventStream via take_pending_triggered().
        #
        # For scheduled events, only check thresholds on the target domain
        # (matching old _handle_heartbeat behavior). For other events, check
        # all domains (matching old process_tick behavior).
        self._pending_triggered: list[SimEvent] = []
        if event.origin == "scheduled":
            from aisim.engine.scheduled_dispatcher import SCHEDULED_ROUTES
            route = SCHEDULED_ROUTES.get(event.event_type)
            target_domains: list[Domain] = []
            if route is not None:
                target = next(
                    (d for d in self.domains if d.name == route.domain_name),
                    None,
                )
                if target is not None:
                    target_domains = [target]
        else:
            target_domains = list(self.domains)

        for domain in target_domains:
            new_events = self._dispatch_check_thresholds(
                domain, current_time, graph_view,
            )
            for evt in new_events:
                evt.time = current_time + 1.0
                if not evt.origin:
                    evt.origin = "threshold"
                self._pending_triggered.append(evt)

        if self.rule_engine and event.origin != "scheduled":
            rule_events = self.rule_engine.check_thresholds(self.world, current_time)
            for evt in rule_events:
                evt.time = current_time + 1.0
                if not evt.origin:
                    evt.origin = "threshold"
                self._pending_triggered.append(evt)

        self._update_last_solved(current_time, domain_name=target_domains[0].name if len(target_domains) == 1 else None)
        return all_changes

    def take_pending_triggered(self) -> list[SimEvent]:
        """Return and clear triggered events collected by the most recent
        process_event call. Caller (World) enqueues these into the EventStream.
        """
        events = getattr(self, "_pending_triggered", [])
        self._pending_triggered = []
        return events

    def last_solved_at(self, domain_name: str) -> float | None:
        return self._last_domain_solve.get(domain_name)

    def enforce_bounds(self, entity_id: int, component_type: type,
                       bounds: dict[str, tuple[float, float]]) -> list[StateChange]:
        component = self.world.get_component(entity_id, component_type)
        if component is None:
            return []
        anomalies: list[StateChange] = []
        for field_name, (lo, hi) in bounds.items():
            value = getattr(component, field_name, None)
            if value is None or not isinstance(value, (int, float)):
                continue
            if value < lo:
                setattr(component, field_name, lo)
                anomalies.append(StateChange(
                    tick=0.0, entity_id=entity_id,
                    component=component_type.__name__, field=field_name,
                    old_value=value, new_value=lo,
                    domain="engine", trigger="bounds:clamped",
                ))
            elif value > hi:
                setattr(component, field_name, hi)
                anomalies.append(StateChange(
                    tick=0.0, entity_id=entity_id,
                    component=component_type.__name__, field=field_name,
                    old_value=value, new_value=hi,
                    domain="engine", trigger="bounds:clamped",
                ))
        return anomalies

    def _enforce_all_bounds(self, current_time: float) -> list[StateChange]:
        anomalies: list[StateChange] = []
        for component_type, bounds in _BOUNDS_REGISTRY.items():
            for eid, (_comp,) in self.world.get_entities_with(component_type):
                for a in self.enforce_bounds(eid, component_type, bounds):
                    a.tick = current_time
                    anomalies.append(a)
        return anomalies

    def _dispatch_handle_event(
        self, domain: Domain, event: SimEvent, graph_view: "GraphCache"
    ) -> list[StateChange]:
        """Call domain.handle_event, passing graph if the method accepts it."""
        try:
            import inspect
            sig = inspect.signature(domain.handle_event)
            if "graph" in sig.parameters:
                return domain.handle_event(event, self.world, graph=graph_view)
        except (TypeError, ValueError):
            pass
        return domain.handle_event(event, self.world)

    def _dispatch_check_thresholds(
        self, domain: Domain, current_time: float, graph_view: "GraphCache"
    ) -> list[SimEvent]:
        """Call domain.check_thresholds, passing graph if accepted."""
        try:
            import inspect
            sig = inspect.signature(domain.check_thresholds)
            if "graph" in sig.parameters:
                return domain.check_thresholds(
                    self.world, current_time, graph=graph_view
                )
        except (TypeError, ValueError):
            pass
        return domain.check_thresholds(self.world, current_time)

    def _get_subscriptions(self, domain: Domain) -> set[str]:
        return getattr(domain, "event_types", set())

    def _get_dt(self, current_time: float, entity_ids: set[int]) -> float:
        if not entity_ids or not self._last_solved:
            return 1.0
        oldest = min(self._last_solved.get(eid, 0.0) for eid in entity_ids)
        return max(current_time - oldest, 0.1)

    def _update_last_solved(self, current_time: float, domain_name: str | None = None) -> None:
        for eid, _ in self.world.get_entities_with(Economy):
            self._last_solved[eid] = current_time
        if domain_name:
            self._last_domain_solve[domain_name] = current_time
