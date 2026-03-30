from __future__ import annotations

from aisim.components.finance import Finance
from aisim.components.economy import Economy
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph


class FinanceDomain:
    name = "finance"
    owns = [Finance]
    reads = [Economy]
    event_types = {"rate_hike", "rate_cut", "currency_crisis", "market_crash", "economic_crisis"}
    heartbeat_interval = 7.0

    def __init__(self) -> None:
        self._cooldowns: dict[tuple[int, str], float] = {}

    def _can_fire(self, eid: int, event_type: str, current_time: float, cooldown: float = 30.0) -> bool:
        key = (eid, event_type)
        last = self._cooldowns.get(key, -999.0)
        if current_time - last < cooldown:
            return False
        self._cooldowns[key] = current_time
        return True

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []

        fin = world.get_component(event.source, Finance)
        if fin is None:
            return changes

        if event.event_type == "economic_crisis":
            old = fin.stock_market_index
            fin.stock_market_index *= 0.85  # 15% crash
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Finance",
                field="stock_market_index", old_value=old, new_value=fin.stock_market_index,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            return changes

        if event.event_type == "rate_hike":
            old = fin.interest_rate
            fin.interest_rate = min(fin.interest_rate + event.payload.get("amount", 0.0025), 0.50)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Finance",
                field="interest_rate", old_value=old, new_value=fin.interest_rate,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "rate_cut":
            old = fin.interest_rate
            fin.interest_rate = max(fin.interest_rate - event.payload.get("amount", 0.0025), -0.01)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Finance",
                field="interest_rate", old_value=old, new_value=fin.interest_rate,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "market_crash":
            old = fin.stock_market_index
            fin.stock_market_index = max(fin.stock_market_index * 0.8, 0.01)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Finance",
                field="stock_market_index", old_value=old, new_value=fin.stock_market_index,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []

        for eid, (fin,) in world.get_entities_with(Finance):
            econ = world.get_component(eid, Economy)

            # Stock market tracks GDP growth
            old_smi = fin.stock_market_index
            if econ is not None:
                if econ.gdp > 0:
                    fin.stock_market_index += 0.0002 * dt
                else:
                    fin.stock_market_index -= 0.0003 * dt
            else:
                fin.stock_market_index += 0.0002 * dt
            fin.stock_market_index = max(0.01, min(10.0, fin.stock_market_index))
            if fin.stock_market_index != old_smi:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Finance",
                    field="stock_market_index", old_value=old_smi, new_value=fin.stock_market_index,
                    domain=self.name, trigger="continuous:stock_market_gdp",
                ))

            if econ is not None:
                # Taylor Rule: r* + inflation + 0.5*(inflation - 2%) + 0.5*output_gap
                # Simplified: no output gap measurement available
                target = max(0.0, econ.inflation + 0.5 * (econ.inflation - 0.02) + 0.01)
                # Smooth adjustment (rho=0.95 per tick)
                old_ir = fin.interest_rate
                rho = world.coefficients.taylor_smoothing
                fin.interest_rate = rho * fin.interest_rate + (1 - rho) * target
                fin.interest_rate = max(-0.01, min(0.50, fin.interest_rate))
                if fin.interest_rate != old_ir:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Finance",
                        field="interest_rate", old_value=old_ir, new_value=fin.interest_rate,
                        domain=self.name, trigger="continuous:taylor_rule",
                    ))

                # Trade deficit → exchange rate pressure
                if econ.trade_balance < 0 and econ.gdp > 0:
                    deficit_ratio = econ.trade_balance / econ.gdp  # negative
                    old_er = fin.exchange_rate_index
                    fin.exchange_rate_index += world.coefficients.exchange_rate_pressure * deficit_ratio * dt
                    fin.exchange_rate_index = max(0.01, min(100.0, fin.exchange_rate_index))
                    if fin.exchange_rate_index != old_er:
                        changes.append(StateChange(
                            tick=0.0, entity_id=eid, component="Finance",
                            field="exchange_rate_index", old_value=old_er, new_value=fin.exchange_rate_index,
                            domain=self.name, trigger="continuous:exchange_rate_pressure",
                        ))

                # Foreign reserves flow with trade balance
                old_fr = fin.foreign_reserves
                fin.foreign_reserves += econ.trade_balance / 365.0 * dt
                fin.foreign_reserves = max(0.0, min(10e12, fin.foreign_reserves))
                if fin.foreign_reserves != old_fr:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Finance",
                        field="foreign_reserves", old_value=old_fr, new_value=fin.foreign_reserves,
                        domain=self.name, trigger="continuous:reserves_flow",
                    ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (fin,) in world.get_entities_with(Finance):
            econ = world.get_component(eid, Economy)

            # Currency crisis: reserves < 1 month of imports
            if econ is not None and econ.trade_balance < 0:
                monthly_imports = abs(econ.trade_balance) / 12.0
                if monthly_imports > 0 and fin.foreign_reserves < monthly_imports:
                    if self._can_fire(eid, "currency_crisis", current_time):
                        events.append(SimEvent(
                            time=0.0, priority=1, event_type="currency_crisis",
                            source=eid, target=None,
                            payload={"foreign_reserves": fin.foreign_reserves,
                                     "monthly_imports": monthly_imports},
                            caused_by=[],
                        ))

            # Cascading market crash
            if fin.stock_market_index < 0.5 and self._can_fire(eid, "market_crash", current_time):
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="market_crash",
                    source=eid, target=None,
                    payload={"stock_market_index": fin.stock_market_index},
                    caused_by=[],
                ))

        return events
