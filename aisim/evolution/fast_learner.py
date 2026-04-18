from __future__ import annotations

import os
from typing import TYPE_CHECKING, Protocol

import yaml

if TYPE_CHECKING:
    import duckdb
    from aisim.evolution.prediction_matcher import MatchReport


MIN_SAMPLES_FOR_ACCURACY = 10


_REGIONS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "data", "regions.yaml",
)


class _RegistryProtocol(Protocol):
    def name_of(self, eid: int) -> str: ...


class FastLearner:
    def __init__(
        self,
        duck_conn: "duckdb.DuckDBPyConnection",
        registry: "_RegistryProtocol | None" = None,
        regions_path: str | None = None,
    ) -> None:
        self._duck = duck_conn
        self._registry = registry
        self._regions = self._load_regions(regions_path or _REGIONS_PATH)
        self._country_to_regions = self._build_reverse_map()
        self._init_schema()

    def _load_regions(self, path: str) -> dict[str, list[str]]:
        if not os.path.exists(path):
            return {}
        with open(path) as f:
            return yaml.safe_load(f) or {}

    def _build_reverse_map(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for region, countries in self._regions.items():
            for c in countries:
                out.setdefault(c, []).append(region)
        return out

    def _init_schema(self) -> None:
        self._duck.execute("""
            CREATE TABLE IF NOT EXISTS path_signature_counts (
                path_signature VARCHAR PRIMARY KEY,
                confirmed INT DEFAULT 0,
                missed INT DEFAULT 0
            )
        """)
        self._duck.execute("""
            CREATE TABLE IF NOT EXISTS edge_type_counts (
                edge_type VARCHAR PRIMARY KEY,
                confirmed INT DEFAULT 0,
                missed INT DEFAULT 0
            )
        """)
        self._duck.execute("""
            CREATE TABLE IF NOT EXISTS region_counts (
                region VARCHAR PRIMARY KEY,
                confirmed INT DEFAULT 0,
                missed INT DEFAULT 0
            )
        """)
        self._duck.execute(f"""
            CREATE OR REPLACE VIEW path_signature_accuracy AS
            SELECT path_signature, confirmed, missed,
                   CASE WHEN confirmed + missed < {MIN_SAMPLES_FOR_ACCURACY}
                        THEN NULL
                        ELSE CAST(confirmed AS DOUBLE) / (confirmed + missed)
                   END AS accuracy
            FROM path_signature_counts
        """)
        self._duck.execute(f"""
            CREATE OR REPLACE VIEW edge_type_accuracy AS
            SELECT edge_type, confirmed, missed,
                   CASE WHEN confirmed + missed < {MIN_SAMPLES_FOR_ACCURACY}
                        THEN NULL
                        ELSE CAST(confirmed AS DOUBLE) / (confirmed + missed)
                   END AS accuracy
            FROM edge_type_counts
        """)
        self._duck.execute(f"""
            CREATE OR REPLACE VIEW region_accuracy AS
            SELECT region, confirmed, missed,
                   CASE WHEN confirmed + missed < {MIN_SAMPLES_FOR_ACCURACY}
                        THEN NULL
                        ELSE CAST(confirmed AS DOUBLE) / (confirmed + missed)
                   END AS accuracy
            FROM region_counts
        """)

    def update(self, report: "MatchReport") -> None:
        for outcome in report.confirmed:
            self._bump_path(outcome.prediction.path_signature, confirmed=True)
            self._bump_edge_type_leading(outcome.prediction.path_signature,
                                         confirmed=True)
            self._bump_region(outcome.prediction.target_eid, confirmed=True)
        for missed in report.missed:
            self._bump_path(missed.path_signature, confirmed=False)
            self._bump_edge_type_leading(missed.path_signature,
                                         confirmed=False)
            self._bump_region(missed.target_eid, confirmed=False)

    def _bump_path(self, signature: str, confirmed: bool) -> None:
        self._duck.execute(
            "INSERT INTO path_signature_counts (path_signature, confirmed, missed) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT (path_signature) DO UPDATE SET "
            "confirmed = path_signature_counts.confirmed + excluded.confirmed, "
            "missed = path_signature_counts.missed + excluded.missed",
            [signature, 1 if confirmed else 0, 0 if confirmed else 1],
        )

    def _bump_edge_type_leading(self, signature: str, confirmed: bool) -> None:
        leading = signature.split("|", 1)[0] if signature else "UNKNOWN"
        self._duck.execute(
            "INSERT INTO edge_type_counts (edge_type, confirmed, missed) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT (edge_type) DO UPDATE SET "
            "confirmed = edge_type_counts.confirmed + excluded.confirmed, "
            "missed = edge_type_counts.missed + excluded.missed",
            [leading, 1 if confirmed else 0, 0 if confirmed else 1],
        )

    def _bump_region(self, target_eid: int, confirmed: bool) -> None:
        if self._registry is None:
            return
        name = self._registry.name_of(target_eid)
        regions = self._country_to_regions.get(name, [])
        for region in regions:
            self._duck.execute(
                "INSERT INTO region_counts (region, confirmed, missed) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT (region) DO UPDATE SET "
                "confirmed = region_counts.confirmed + excluded.confirmed, "
                "missed = region_counts.missed + excluded.missed",
                [region, 1 if confirmed else 0, 0 if confirmed else 1],
            )
