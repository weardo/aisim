"""Database-driven rules engine with parameterized effect templates.

Replaces ~60% of hardcoded Python domain logic with DuckDB-backed rules.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

import duckdb

from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange

from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.social import Social
from aisim.components.finance import Finance
from aisim.components.technology import Technology
from aisim.components.climate import Climate
from aisim.components.energy import Energy
from aisim.components.demographics import Demographics
from aisim.components.diplomacy import Diplomacy
from aisim.components.regulatory import Regulatory
from aisim.components.media import Media
from aisim.components.corporation import Corporation
from aisim.components.history import HistoricalContext

logger = logging.getLogger("aisim.rules")

# Component name → type mapping
COMPONENT_MAP: dict[str, type] = {
    "Economy": Economy, "Military": Military, "Social": Social,
    "Finance": Finance, "Technology": Technology, "Climate": Climate,
    "Energy": Energy, "Demographics": Demographics, "Diplomacy": Diplomacy,
    "Regulatory": Regulatory, "Media": Media, "Corporation": Corporation,
    "HistoricalContext": HistoricalContext,
}

# Template function signature
TemplateFn = Callable[..., float]


def _linear_drag(source_value, target_value, coefficient, threshold,
                 magnitude, dt, period, floor) -> float:
    excess = source_value - threshold
    if excess <= 0:
        return target_value
    return target_value + (-(excess) * coefficient * target_value * dt / period)


def _proportional_boost(source_value, target_value, coefficient, threshold,
                        magnitude, dt, period, floor) -> float:
    return target_value + (source_value * coefficient * target_value * dt / period)


def _linear_pressure(source_value, target_value, coefficient, threshold,
                     magnitude, dt, period, floor) -> float:
    excess = source_value - threshold
    if excess <= 0:
        return target_value
    return target_value + (excess * coefficient * dt / period)


def _self_growth(source_value, target_value, coefficient, threshold,
                 magnitude, dt, period, floor) -> float:
    return target_value + (magnitude * target_value * dt / period)


def _compound_boost(source_value, target_value, coefficient, threshold,
                    magnitude, dt, period, floor, source_value_2=0) -> float:
    return target_value + (source_value * source_value_2 * coefficient * target_value * dt / period)


def _multiplicative(source_value, target_value, coefficient, threshold,
                    magnitude, dt, period, floor) -> float:
    return target_value * (1 - coefficient * source_value * dt / period)


def _pressure(source_value, target_value, coefficient, threshold,
              magnitude, dt, period, floor) -> float:
    return target_value + (coefficient * source_value * dt / period)


def _shock_multiply(source_value, target_value, coefficient, threshold,
                    magnitude, dt, period, floor) -> float:
    return target_value * (1 + magnitude)


def _shock_add(source_value, target_value, coefficient, threshold,
               magnitude, dt, period, floor) -> float:
    return target_value + magnitude


def _shock_set(source_value, target_value, coefficient, threshold,
               magnitude, dt, period, floor) -> float:
    return magnitude


def _decay(source_value, target_value, coefficient, threshold,
           magnitude, dt, period, floor) -> float:
    new_val = target_value - magnitude * dt / period
    return max(new_val, floor if floor is not None else 0.0)


def _floor_enforce(source_value, target_value, coefficient, threshold,
                   magnitude, dt, period, floor) -> float:
    if floor is not None and target_value < floor:
        return floor
    return target_value


TEMPLATES: dict[str, TemplateFn] = {
    "linear_drag": _linear_drag,
    "proportional_boost": _proportional_boost,
    "linear_pressure": _linear_pressure,
    "self_growth": _self_growth,
    "compound_boost": _compound_boost,
    "multiplicative": _multiplicative,
    "pressure": _pressure,
    "shock_multiply": _shock_multiply,
    "shock_add": _shock_add,
    "shock_set": _shock_set,
    "decay": _decay,
    "floor_enforce": _floor_enforce,
}

# Operators for threshold comparison
OPERATORS = {
    ">": lambda a, b: a > b,
    "<": lambda a, b: a < b,
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
}

# Aggregate clamp bounds: field → max fraction change per tick
AGGREGATE_CLAMPS: dict[str, float] = {
    "Economy.gdp": 0.01,
    "Economy.inflation": 0.05,
    "Social.stability_index": 0.05,
    "Social.unrest_level": 0.05,
    "Social.public_trust": 0.05,
    "Finance.interest_rate": 0.02,
    "Finance.stock_market_index": 0.05,
    "Military.strength": 0.02,
    "Demographics.population": 0.001,
    "Climate.co2_emissions": 0.01,
}


class RuleEngine:
    """Evaluates database rules against world state."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._con = duckdb.connect(db_path, read_only=True)

        # Cache rules at init (read once, not per tick)
        self._rules = self._load_table("rules")
        self._event_rules = self._load_table("event_rules")
        self._threshold_rules = self._load_table("threshold_rules")
        self._coefficients = self._load_coefficients()

        self._cooldowns: dict[tuple[int, str], float] = {}
        self._component_cache: dict[int, dict[str, Any]] = {}

        self._validate_rules()

    def _load_table(self, table: str) -> list[dict]:
        try:
            cols = [desc[0] for desc in self._con.execute(f"SELECT * FROM {table} LIMIT 0").description]
            rows = self._con.execute(f"SELECT * FROM {table} WHERE enabled = TRUE ORDER BY id").fetchall()
            return [dict(zip(cols, row)) for row in rows]
        except Exception:
            return []

    def _load_coefficients(self) -> dict[str, float]:
        try:
            rows = self._con.execute("SELECT name, value FROM coefficients").fetchall()
            return {name: val for name, val in rows}
        except Exception:
            return {}

    def _validate_rules(self) -> None:
        """Validate all rules reference valid components and fields at startup."""
        errors = []
        for rule in self._rules:
            if rule["source_component"] not in COMPONENT_MAP:
                errors.append(f"Rule '{rule['name']}': unknown source_component '{rule['source_component']}'")
            if rule["target_component"] not in COMPONENT_MAP:
                errors.append(f"Rule '{rule['name']}': unknown target_component '{rule['target_component']}'")
            if rule["effect_type"] not in TEMPLATES:
                errors.append(f"Rule '{rule['name']}': unknown effect_type '{rule['effect_type']}'")
            if rule.get("coefficient_name") and rule["coefficient_name"] not in self._coefficients:
                errors.append(f"Rule '{rule['name']}': unknown coefficient '{rule['coefficient_name']}'")
        if errors:
            for e in errors:
                logger.warning(e)

    def reload_rules(self) -> None:
        """Reload rules from database (e.g., after dashboard changes)."""
        self._rules = self._load_table("rules")
        self._event_rules = self._load_table("event_rules")
        self._threshold_rules = self._load_table("threshold_rules")
        self._coefficients = self._load_coefficients()

    def _clear_cache(self) -> None:
        self._component_cache.clear()

    def _get_field(self, world: WorldState, eid: int, component_name: str, field_name: str) -> float | None:
        cache_key = (eid, component_name)
        if cache_key not in self._component_cache:
            comp_type = COMPONENT_MAP.get(component_name)
            if comp_type is None:
                return None
            comp = world.get_component(eid, comp_type)
            self._component_cache[cache_key] = comp
        comp = self._component_cache.get(cache_key)
        if comp is None:
            return None
        val = getattr(comp, field_name, None)
        if isinstance(val, (int, float)):
            return float(val)
        return None

    def _set_field(self, world: WorldState, eid: int, component_name: str,
                   field_name: str, value: float) -> None:
        comp_type = COMPONENT_MAP.get(component_name)
        if comp_type is None:
            return
        comp = world.get_component(eid, comp_type)
        if comp is not None:
            setattr(comp, field_name, value)

    def _get_coefficient(self, name: str | None) -> float:
        if name is None:
            return 0.0
        return self._coefficients.get(name, 0.0)

    def _evaluate_condition(self, value: float, operator: str, threshold: float) -> bool:
        op_fn = OPERATORS.get(operator)
        if op_fn is None:
            return value > threshold
        return op_fn(value, threshold)

    def _can_fire(self, eid: int, event_type: str, current_time: float,
                  cooldown: float) -> bool:
        key = (eid, event_type)
        last = self._cooldowns.get(key, -9999.0)
        if current_time - last < cooldown:
            return False
        self._cooldowns[key] = current_time
        return True

    def _clamp(self, value: float, min_val: float | None, max_val: float | None) -> float:
        if min_val is not None and value < min_val:
            return min_val
        if max_val is not None and value > max_val:
            return max_val
        return value

    def process_continuous_rules(self, world: WorldState, dt: float,
                                  current_time: float) -> list[StateChange]:
        """Process all enabled continuous rules."""
        self._clear_cache()
        changes: list[StateChange] = []

        # Track original values for aggregate clamping
        originals: dict[tuple[int, str, str], float] = {}

        # Sort by execution_order
        sorted_rules = sorted(self._rules, key=lambda r: (r.get("execution_order", 100), r["id"]))

        for rule in sorted_rules:
            if rule.get("category") == "event_only":
                continue

            template_fn = TEMPLATES.get(rule["effect_type"])
            if template_fn is None:
                continue

            coefficient = self._get_coefficient(rule.get("coefficient_name"))
            operator = rule.get("operator", ">")

            # Get all entities with both source and target components
            src_type = COMPONENT_MAP.get(rule["source_component"])
            tgt_type = COMPONENT_MAP.get(rule["target_component"])
            if src_type is None or tgt_type is None:
                continue

            import esper
            world._activate()
            for eid in list(esper._entities.keys()):
                src_val = self._get_field(world, eid, rule["source_component"], rule["source_field"])
                tgt_val = self._get_field(world, eid, rule["target_component"], rule["target_field"])

                if src_val is None or tgt_val is None:
                    continue

                # Check threshold with operator
                if rule["threshold"] != 0 and not self._evaluate_condition(src_val, operator, rule["threshold"]):
                    continue

                # Track original for aggregate clamping
                clamp_key = (eid, rule["target_component"], rule["target_field"])
                if clamp_key not in originals:
                    originals[clamp_key] = tgt_val

                # Get source_value_2 for compound_boost
                kwargs = dict(
                    source_value=src_val, target_value=tgt_val,
                    coefficient=coefficient, threshold=rule["threshold"],
                    magnitude=rule.get("magnitude", 0),
                    dt=dt, period=rule.get("period", 365),
                    floor=rule.get("floor_value"),
                )

                if rule["effect_type"] == "compound_boost" and rule.get("source_field_2"):
                    src_comp_2 = rule.get("source_component_2") or rule["source_component"]
                    src_val_2 = self._get_field(world, eid, src_comp_2, rule["source_field_2"])
                    kwargs["source_value_2"] = src_val_2 or 0

                new_val = template_fn(**kwargs)

                # Per-rule clamp
                new_val = self._clamp(new_val, rule.get("min_value"), rule.get("max_value"))

                if new_val != tgt_val:
                    self._set_field(world, eid, rule["target_component"],
                                    rule["target_field"], new_val)
                    # Update cache
                    cache_key = (eid, rule["target_component"])
                    if cache_key in self._component_cache and self._component_cache[cache_key] is not None:
                        setattr(self._component_cache[cache_key], rule["target_field"], new_val)

                    changes.append(StateChange(
                        tick=current_time, entity_id=eid,
                        component=rule["target_component"],
                        field=rule["target_field"],
                        old_value=tgt_val, new_value=new_val,
                        domain="rule_engine",
                        trigger=f"rule:{rule['name']}",
                    ))

        # Aggregate clamping
        for (eid, comp, field), original in originals.items():
            clamp_key = f"{comp}.{field}"
            max_fraction = AGGREGATE_CLAMPS.get(clamp_key)
            if max_fraction is None:
                continue
            current = self._get_field(world, eid, comp, field)
            if current is None or original == 0:
                continue
            delta = current - original
            max_delta = abs(original) * max_fraction
            if abs(delta) > max_delta:
                clamped = original + (max_delta if delta > 0 else -max_delta)
                self._set_field(world, eid, comp, field, clamped)

        return changes

    def process_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        """Process event rules for the given event."""
        changes: list[StateChange] = []

        matching = [r for r in self._event_rules if r["event_type"] == event.event_type]
        if not matching:
            return changes

        for rule in matching:
            template_fn = TEMPLATES.get(rule["effect_type"])
            if template_fn is None:
                continue

            # Resolve magnitude (from severity map or fixed)
            magnitude = rule.get("magnitude", 0)
            if rule.get("severity_key") and rule.get("magnitude_map"):
                severity = event.payload.get(rule["severity_key"], "")
                mag_map = json.loads(rule["magnitude_map"])
                magnitude = mag_map.get(severity, magnitude)

            # Resolve coefficient multiplier
            coeff = self._get_coefficient(rule.get("coefficient_name"))
            if coeff and magnitude:
                magnitude *= coeff

            # Resolve scope
            entities = self._resolve_scope(event, rule.get("scope", "source_only"), world)

            for eid in entities:
                tgt_val = self._get_field(world, eid, rule["target_component"], rule["target_field"])
                if tgt_val is None:
                    continue

                new_val = template_fn(
                    source_value=0, target_value=tgt_val, coefficient=0,
                    threshold=0, magnitude=magnitude, dt=0, period=1, floor=None,
                )

                new_val = self._clamp(new_val, rule.get("min_value"), rule.get("max_value"))

                if new_val != tgt_val:
                    self._set_field(world, eid, rule["target_component"],
                                    rule["target_field"], new_val)
                    changes.append(StateChange(
                        tick=event.time, entity_id=eid,
                        component=rule["target_component"],
                        field=rule["target_field"],
                        old_value=tgt_val, new_value=new_val,
                        domain="rule_engine",
                        trigger=f"event_rule:{event.event_type}",
                    ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float) -> list[SimEvent]:
        """Check threshold rules and emit events."""
        events: list[SimEvent] = []

        import esper
        world._activate()

        for rule in self._threshold_rules:
            src_type = COMPONENT_MAP.get(rule["source_component"])
            if src_type is None:
                continue

            for eid in list(esper._entities.keys()):
                val = self._get_field(world, eid, rule["source_component"], rule["source_field"])
                if val is None:
                    continue

                condition_met = self._evaluate_condition(val, rule["operator"], rule["threshold"])

                # Check second condition if present
                if rule.get("source_field_2"):
                    comp2 = rule.get("source_component_2") or rule["source_component"]
                    val2 = self._get_field(world, eid, comp2, rule["source_field_2"])
                    if val2 is not None and rule.get("operator_2") and rule.get("threshold_2") is not None:
                        cond2 = self._evaluate_condition(val2, rule["operator_2"], rule["threshold_2"])
                        logic = rule.get("condition_logic", "AND")
                        if logic == "AND":
                            condition_met = condition_met and cond2
                        else:
                            condition_met = condition_met or cond2

                if condition_met:
                    if self._can_fire(eid, rule["emit_event"], current_time, rule.get("cooldown_days", 30)):
                        events.append(SimEvent(
                            time=current_time + 1.0, priority=1,
                            event_type=rule["emit_event"],
                            source=eid, target=None,
                            payload={}, caused_by=[],
                        ))

        return events

    def _resolve_scope(self, event: SimEvent, scope: str, world: WorldState) -> list[int]:
        """Resolve which entities an event rule applies to."""
        import esper
        world._activate()
        all_eids = list(esper._entities.keys())

        if scope == "source_only":
            return [event.source] if event.source is not None else []
        elif scope == "target_only":
            return [event.target] if event.target is not None else []
        elif scope == "both":
            result = []
            if event.source is not None:
                result.append(event.source)
            if event.target is not None and event.target != event.source:
                result.append(event.target)
            return result
        elif scope == "all":
            return all_eids
        elif scope == "all_except_source":
            return [eid for eid in all_eids if eid != event.source]
        else:
            return [event.source] if event.source is not None else []

    def get_enabled_rule_names(self) -> set[str]:
        """Return set of enabled rule names (for migration flag checks)."""
        return {r["name"] for r in self._rules}

    def close(self) -> None:
        self._con.close()
