from __future__ import annotations

import duckdb
import pytest

from aisim.evolution.fast_learner import FastLearner
from aisim.evolution.prediction_matcher import (
    MatchOutcome, MatchReport, PendingPrediction,
)


def _fake_prediction(path_signature="SANCTIONS", target_eid=0):
    return PendingPrediction(
        prediction_id=1, source_event_id=10, target_eid=target_eid,
        component="Economy", field="gdp", impact=-1e9,
        horizon_days=30, confidence=0.7, path_signature=path_signature,
        created_tick=0.0, pending_until_tick=30.0,
    )


def test_fast_learner_updates_path_signature_counts():
    duck = duckdb.connect(":memory:")
    fl = FastLearner(duck_conn=duck)
    report = MatchReport(
        confirmed=[MatchOutcome(
            prediction=_fake_prediction(), observation=None,  # type: ignore
            score=0.5, horizon_days_used=30,
        )],
    )
    fl.update(report)
    rows = duck.execute(
        "SELECT confirmed, missed FROM path_signature_counts "
        "WHERE path_signature = 'SANCTIONS'"
    ).fetchone()
    assert rows == (1, 0)


def test_fast_learner_missed_increments_missed_column():
    duck = duckdb.connect(":memory:")
    fl = FastLearner(duck_conn=duck)
    report = MatchReport(missed=[_fake_prediction()])
    fl.update(report)
    rows = duck.execute(
        "SELECT confirmed, missed FROM path_signature_counts "
        "WHERE path_signature = 'SANCTIONS'"
    ).fetchone()
    assert rows == (0, 1)


def test_fast_learner_edge_type_fallback_counts_leading_edge():
    duck = duckdb.connect(":memory:")
    fl = FastLearner(duck_conn=duck)
    report = MatchReport(confirmed=[MatchOutcome(
        prediction=_fake_prediction(path_signature="TRADES_WITH|RIVALS|SANCTIONS"),
        observation=None, score=0.5, horizon_days_used=30,  # type: ignore
    )])
    fl.update(report)
    row = duck.execute(
        "SELECT confirmed FROM edge_type_counts WHERE edge_type='TRADES_WITH'"
    ).fetchone()
    assert row == (1,)


def test_fast_learner_region_counts_by_target():
    duck = duckdb.connect(":memory:")
    class _Reg:
        def name_of(self, eid):
            return {0: "usa", 1: "russia"}[eid]
    fl = FastLearner(duck_conn=duck, registry=_Reg())
    report = MatchReport(confirmed=[MatchOutcome(
        prediction=_fake_prediction(target_eid=1),  # russia → BRICS
        observation=None, score=0.5, horizon_days_used=30,  # type: ignore
    )])
    fl.update(report)
    row = duck.execute(
        "SELECT confirmed FROM region_counts WHERE region = 'BRICS'"
    ).fetchone()
    assert row == (1,)


def test_path_signature_accuracy_view_min_sample_floor():
    duck = duckdb.connect(":memory:")
    fl = FastLearner(duck_conn=duck)
    for _ in range(5):
        fl.update(MatchReport(confirmed=[MatchOutcome(
            prediction=_fake_prediction(), observation=None,  # type: ignore
            score=0.5, horizon_days_used=30,
        )]))
    row = duck.execute(
        "SELECT accuracy FROM path_signature_accuracy "
        "WHERE path_signature = 'SANCTIONS'"
    ).fetchone()
    assert row is not None and row[0] is None
