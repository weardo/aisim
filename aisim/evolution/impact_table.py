from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    import duckdb
    from aisim.engine.ecs import WorldState


_DEFAULT_YAML_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "data", "event_impact_table.yaml",
)


PRIOR_WEIGHT = 10
MIN_SAMPLES = 20


@dataclass(frozen=True)
class ImpactRule:
    component: str
    field: str | None
    direction: int
    strength: float
    applies_to: str   # 'source' | 'target'


class ImpactTable:
    """Three-layer resolver: static YAML + per-domain enrichment +
    self-calibrated counters."""

    def __init__(
        self,
        yaml_path: str | None = None,
        duck_conn: "duckdb.DuckDBPyConnection | None" = None,
        domains: list | None = None,
    ) -> None:
        self._yaml_path = yaml_path or _DEFAULT_YAML_PATH
        self._static: dict[str, dict[str, list[dict]]] = self._load_static()
        self._domains = domains or []
        self._duck = duck_conn
        if self._duck is not None:
            self._init_schema()

    def _load_static(self) -> dict:
        if not os.path.exists(self._yaml_path):
            return {}
        with open(self._yaml_path) as f:
            return yaml.safe_load(f) or {}

    def _init_schema(self) -> None:
        self._duck.execute("""
            CREATE TABLE IF NOT EXISTS match_counters (
                event_type VARCHAR,
                component VARCHAR,
                field VARCHAR,
                direction INT,
                confirmed INT DEFAULT 0,
                missed INT DEFAULT 0,
                total_samples INT DEFAULT 0,
                prior_strength DOUBLE,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (event_type, component, field, direction)
            )
        """)

    def resolve(
        self,
        event_type: str,
        source: int,
        target: int,
        world_state,
    ) -> list[ImpactRule]:
        rules: list[ImpactRule] = []
        entry = self._static.get(event_type, {})
        for applies_to, specs in entry.items():
            for spec in specs:
                rules.append(ImpactRule(
                    component=spec["component"],
                    field=spec.get("field"),
                    direction=int(spec["direction"]),
                    strength=float(spec["strength"]),
                    applies_to=applies_to,
                ))

        # Layer 2: per-domain enrichment
        for domain in self._domains:
            method = getattr(domain, "event_impact", None)
            if method is not None:
                extra = method(event_type, source, target, world_state) or []
                rules.extend(extra)

        # Layer 3: counter-learned strength override
        if self._duck is not None:
            for i, r in enumerate(rules):
                learned = self.strength_for(event_type, r.component,
                                            r.field, r.direction)
                if learned is not None:
                    rules[i] = ImpactRule(
                        component=r.component, field=r.field,
                        direction=r.direction, strength=learned,
                        applies_to=r.applies_to,
                    )

        if not rules:
            # Coarse bucket fallback
            rules = [ImpactRule(
                component="_ANY", field=None, direction=-1, strength=0.3,
                applies_to="target",
            )]

        return rules

    def strength_for(
        self,
        event_type: str,
        component: str,
        field: str | None,
        direction: int,
    ) -> float | None:
        """Return beta-binomial smoothed strength if enough samples, else None."""
        if self._duck is None:
            return None
        row = self._duck.execute(
            "SELECT confirmed, missed, total_samples, prior_strength "
            "FROM match_counters "
            "WHERE event_type=? AND component=? AND field=? AND direction=?",
            [event_type, component, field or "", direction],
        ).fetchone()
        if row is None:
            return None
        confirmed, missed, total, prior = row
        if total < MIN_SAMPLES:
            return None
        prior = prior if prior is not None else 0.5
        return (confirmed + prior * PRIOR_WEIGHT) / (total + PRIOR_WEIGHT)

    def increment_counter(
        self,
        event_type: str,
        component: str,
        field: str | None,
        direction: int,
        confirmed: bool,
    ) -> None:
        if self._duck is None:
            return
        self._duck.execute(
            "INSERT INTO match_counters "
            "(event_type, component, field, direction, confirmed, missed, "
            "total_samples, prior_strength) "
            "VALUES (?, ?, ?, ?, ?, ?, 1, 0.5) "
            "ON CONFLICT (event_type, component, field, direction) DO UPDATE "
            "SET confirmed = match_counters.confirmed + excluded.confirmed, "
            "    missed = match_counters.missed + excluded.missed, "
            "    total_samples = match_counters.total_samples + 1, "
            "    last_updated = now()",
            [event_type, component, field or "", direction,
             1 if confirmed else 0, 0 if confirmed else 1],
        )
