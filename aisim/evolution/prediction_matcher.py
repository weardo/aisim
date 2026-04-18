from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore
    from aisim.evolution.gdelt_archive import ArchivedEvent
    from aisim.evolution.impact_table import ImpactTable


MATCH_THRESHOLD = 0.15


@dataclass
class PendingPrediction:
    prediction_id: int
    source_event_id: int
    target_eid: int
    component: str
    field: str
    impact: float
    horizon_days: int
    confidence: float
    path_signature: str
    created_tick: float
    pending_until_tick: float


@dataclass
class MatchOutcome:
    prediction: PendingPrediction
    observation: "ArchivedEvent"
    score: float
    horizon_days_used: int


@dataclass
class MatchReport:
    confirmed: list[MatchOutcome] = field(default_factory=list)
    missed: list[PendingPrediction] = field(default_factory=list)
    surprise: list["ArchivedEvent"] = field(default_factory=list)
    pending: list[PendingPrediction] = field(default_factory=list)

    def accuracy(self) -> float:
        resolved = len(self.confirmed) + len(self.missed)
        return len(self.confirmed) / resolved if resolved else 0.0


def _observation_confidence(num_mentions: int) -> float:
    import math
    if num_mentions <= 0:
        return 0.0
    return min(math.log(1 + num_mentions) / math.log(101), 1.0)


def _fetch_all_pending(graph: "GraphStore", current_tick: float) -> list[PendingPrediction]:
    """Fetch ALL predictions that are still resolution='pending', including
    those past their horizon (pending_until_tick <= current_tick).
    These are needed so we can populate report.missed before the DB update
    marks them as missed."""
    result = graph._conn.execute(
        "MATCH (p:Prediction) "
        "WHERE p.resolution = 'pending' "
        "RETURN p.prediction_id, p.source_event_id, p.target_eid, "
        "p.component, p.field, p.impact, p.horizon_days, p.confidence, "
        "p.path_signature, p.created_tick, p.pending_until_tick",
    )
    out: list[PendingPrediction] = []
    while result.has_next():
        row = result.get_next()
        out.append(PendingPrediction(
            prediction_id=int(row[0]),
            source_event_id=int(row[1]),
            target_eid=int(row[2]),
            component=row[3],
            field=row[4],
            impact=float(row[5]),
            horizon_days=int(row[6]),
            confidence=float(row[7]),
            path_signature=row[8],
            created_tick=float(row[9]),
            pending_until_tick=float(row[10]),
        ))
    return out


class PredictionMatcher:
    def __init__(
        self,
        graph: "GraphStore",
        impact_table: "ImpactTable",
        match_threshold: float = MATCH_THRESHOLD,
    ) -> None:
        self._graph = graph
        self._table = impact_table
        self._threshold = match_threshold

    def match(
        self,
        observations: list["ArchivedEvent"],
        current_tick: float,
    ) -> MatchReport:
        report = MatchReport()

        # Fetch ALL pending predictions (active + overdue) before any DB updates.
        all_pending = _fetch_all_pending(self._graph, current_tick)

        # Partition: active (within horizon) vs overdue (past horizon)
        active_pending = [p for p in all_pending if p.pending_until_tick > current_tick]
        overdue_pending = [p for p in all_pending if p.pending_until_tick <= current_tick]

        matched_prediction_ids: set[int] = set()
        confirmed_rows: list[dict] = []

        for obs in observations:
            if obs.source_eid is None:
                continue
            rules = self._table.resolve(
                obs.aisim_event_type, obs.source_eid, obs.target_eid,
                world_state=None,
            )
            obs_conf = _observation_confidence(obs.num_mentions)
            matched_any = False
            for rule in rules:
                applies_to_eid = (
                    obs.target_eid if rule.applies_to == "target"
                    else obs.source_eid
                )
                for pred in active_pending:
                    if pred.prediction_id in matched_prediction_ids:
                        continue
                    if pred.target_eid != applies_to_eid:
                        continue
                    if pred.component != rule.component:
                        continue
                    if pred.field is None or rule.field is None:
                        continue
                    if pred.field != rule.field:
                        continue
                    pred_direction = -1 if pred.impact < 0 else (+1 if pred.impact > 0 else 0)
                    if pred_direction != rule.direction:
                        continue
                    if not (pred.created_tick <= current_tick <= pred.pending_until_tick):
                        continue

                    score = rule.strength * obs_conf * pred.confidence
                    if score < self._threshold:
                        continue

                    report.confirmed.append(MatchOutcome(
                        prediction=pred, observation=obs, score=score,
                        horizon_days_used=pred.horizon_days,
                    ))
                    matched_prediction_ids.add(pred.prediction_id)
                    matched_any = True
                    confirmed_rows.append({
                        "prediction_id": pred.prediction_id,
                        "observation_event_id": self._ensure_observation_event(obs),
                        "matched_tick": current_tick,
                        "match_strength": score,
                        "match_horizon_used": pred.horizon_days,
                    })
                    self._table.increment_counter(
                        obs.aisim_event_type, rule.component, rule.field,
                        rule.direction, confirmed=True,
                    )
                    break  # one rule match is enough

            if not matched_any:
                report.surprise.append(obs)

        if confirmed_rows:
            self._graph.bulk_create_confirmed_by(confirmed_rows)

        # Expire missed predictions in the database
        self._graph.mark_predictions_missed(current_tick=current_tick)

        # Classify active predictions that were not confirmed
        for p in active_pending:
            if p.prediction_id not in matched_prediction_ids:
                report.pending.append(p)

        # Overdue predictions that were not confirmed are missed
        for p in overdue_pending:
            if p.prediction_id not in matched_prediction_ids:
                report.missed.append(p)
                self._table.increment_counter(
                    "sanction_imposed", p.component, p.field, -1, confirmed=False,
                )

        return report

    def _ensure_observation_event(self, obs: "ArchivedEvent") -> int:
        """Create a Kuzu Event node for this observation if not already present."""
        # For MVP: always create a fresh Event node per observation.
        # De-duplication can be added later if perf matters.
        return self._graph.create_event(
            event_type=obs.aisim_event_type,
            tick=0.0,
            severity="",
            source_eid=int(obs.source_eid),
            target_eid=obs.target_eid,
            origin="gdelt",
            payload="{}",
        )
