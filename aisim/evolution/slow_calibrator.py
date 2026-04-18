from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    import duckdb


@dataclass
class CalibrationReport:
    scenario: str
    archive_window: tuple
    duration_seconds: float
    iterations: int
    before_loss: float
    after_loss: float
    loss_components_before: dict = field(default_factory=dict)
    loss_components_after: dict = field(default_factory=dict)
    changed_coefficients: dict = field(default_factory=dict)
    match_counter_updates: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)


def compute_event_f1(
    predicted: list,
    observed: list,
    tolerance_days: float = 7,
) -> float:
    """Each tuple: (event_type, source, target, tick).
    Match: same type + source + target, |tick_p - tick_o| <= tolerance."""
    if not predicted and not observed:
        return 1.0
    if not predicted or not observed:
        return 0.0

    matched_obs = set()
    tp = 0
    for p in predicted:
        for j, o in enumerate(observed):
            if j in matched_obs:
                continue
            if p[0] == o[0] and p[1] == o[1] and p[2] == o[2]:
                if abs(p[3] - o[3]) <= tolerance_days:
                    matched_obs.add(j)
                    tp += 1
                    break
    fp = len(predicted) - tp
    fn = len(observed) - len(matched_obs)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def compute_prediction_accuracy_loss(
    confirmed: int, missed: int, surprise: int,
) -> float:
    total = confirmed + missed + surprise
    if total == 0:
        return 0.0
    return (missed + surprise) / total


_DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "config", "phase6.yaml",
)


class SlowCalibrator:
    def __init__(
        self,
        duck_conn: "duckdb.DuckDBPyConnection",
        config_path: str | None = None,
    ) -> None:
        self._duck = duck_conn
        cfg = self._load_config(config_path or _DEFAULT_CONFIG_PATH)
        self._weights = cfg.get("loss_weights", {
            "event_f1": 0.4, "prediction_accuracy": 0.4, "g20_drift": 0.2,
        })

    def _load_config(self, path: str) -> dict:
        if not os.path.exists(path):
            return {}
        with open(path) as f:
            return yaml.safe_load(f) or {}

    def _combine_loss(
        self,
        event_f1: float,
        prediction_accuracy: float,
        g20_drift: float,
    ) -> float:
        event_f1_loss = 1.0 - event_f1
        return (
            self._weights["event_f1"] * event_f1_loss
            + self._weights["prediction_accuracy"] * prediction_accuracy
            + self._weights["g20_drift"] * g20_drift
        )

    def recalibrate(
        self,
        scenario_path: str,
        archive_path: str,
        n_calls: int = 25,
    ) -> CalibrationReport:
        """Run scipy Bayesian optimization against the hybrid loss."""
        import time
        from aisim.calibration.optimizer import run_optimization
        from aisim.scenario import Scenario
        from aisim.world import World
        from aisim.evolution.gdelt_archive import GDELTArchive

        scenario = Scenario.load(scenario_path)
        archive = GDELTArchive(archive_path)
        observed_events = self._archive_events(archive, scenario)

        def loss_fn(coefficients: dict) -> float:
            # Minimal version: run scenario WITHOUT custom coefficients
            # for now, since coefficient injection into World is Phase 7's
            # problem. Just compute the three loss components using a
            # single fresh run.
            world = World.from_scenario(scenario_path)
            world.quiet = True
            try:
                world.run()
                predicted_events = self._extract_predicted_events(world)
                ef1 = compute_event_f1(predicted_events, observed_events)
                pa = self._prediction_accuracy_from_graph(world.graph)
                g20 = self._g20_drift_safe(world)
                return self._combine_loss(ef1, pa, g20)
            finally:
                world.cleanup()

        bounds = self._build_bounds()
        started = time.time()
        if bounds:
            result = run_optimization(loss_fn, bounds, n_calls=n_calls)
            before = result["initial_loss"]
            after = result["best_loss"]
            changes = result.get("changes", {})
        else:
            # No tunable coefficients defined yet — just score once
            loss = loss_fn({})
            before = after = loss
            changes = {}
        elapsed = time.time() - started

        dates = archive.list_dates()
        window = (dates[0], dates[-1]) if dates else (date.today(), date.today())

        return CalibrationReport(
            scenario=scenario.name,
            archive_window=window,
            duration_seconds=elapsed,
            iterations=n_calls if bounds else 1,
            before_loss=before,
            after_loss=after,
            changed_coefficients=changes,
            metadata={
                "aisim_version": self._git_sha(),
                "timestamp": datetime.utcnow().isoformat() + "Z",
            },
        )

    def _archive_events(self, archive, scenario):
        start = date.fromisoformat(scenario.start_date)
        end = start + timedelta(days=scenario.duration_ticks)
        return [
            (e.aisim_event_type, e.source_eid, e.target_eid,
             float((e.date - start).days))
            for e in archive.read(start, end)
            if e.source_eid is not None
        ]

    def _extract_predicted_events(self, world) -> list:
        result = world.graph._conn.execute(
            "MATCH (e:Event) WHERE e.origin <> 'gdelt' "
            "RETURN e.event_type, e.source_eid, e.target_eid, e.tick"
        )
        out = []
        while result.has_next():
            row = result.get_next()
            tgt = int(row[2]) if row[2] is not None else None
            out.append((row[0], int(row[1]), tgt, float(row[3])))
        return out

    def _prediction_accuracy_from_graph(self, graph) -> float:
        try:
            result = graph._conn.execute(
                "MATCH (p:Prediction) "
                "RETURN COUNT(CASE WHEN p.resolution='confirmed' THEN 1 END), "
                "COUNT(CASE WHEN p.resolution='missed' THEN 1 END)"
            )
            if not result.has_next():
                return 0.0
            row = result.get_next()
            confirmed = int(row[0])
            missed = int(row[1])
            return compute_prediction_accuracy_loss(confirmed, missed, surprise=0)
        except Exception:
            return 0.0

    def _g20_drift_safe(self, world) -> float:
        try:
            from aisim.calibration.optimizer import g20_drift_penalty
            return g20_drift_penalty(world)
        except (ImportError, AttributeError):
            return 0.0

    def _build_bounds(self) -> list:
        """Return list of {name, low, high, current} dicts, or [] if none
        configured. Phase 6 MVP: returns [] (no coefficient tuning)."""
        return []

    def _git_sha(self) -> str:
        try:
            import subprocess
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                capture_output=True, text=True, timeout=5,
            )
            return result.stdout.strip() if result.returncode == 0 else "unknown"
        except Exception:
            return "unknown"
