from __future__ import annotations

import pytest

from aisim.evolution.slow_calibrator import (
    CalibrationReport, SlowCalibrator, compute_event_f1,
    compute_prediction_accuracy_loss,
)


def test_event_f1_perfect_match_returns_1():
    predicted = [("sanction_imposed", 0, 1, 10.0)]
    observed = [("sanction_imposed", 0, 1, 12.0)]
    f1 = compute_event_f1(predicted, observed, tolerance_days=7)
    assert f1 == 1.0


def test_event_f1_no_overlap_returns_0():
    f1 = compute_event_f1(
        predicted=[("sanction_imposed", 0, 1, 10.0)],
        observed=[("trade_deal_signed", 0, 1, 10.0)],
        tolerance_days=7,
    )
    assert f1 == 0.0


def test_event_f1_both_empty_returns_1():
    assert compute_event_f1([], []) == 1.0


def test_prediction_accuracy_loss_all_confirmed():
    loss = compute_prediction_accuracy_loss(confirmed=100, missed=0, surprise=0)
    assert loss == 0.0


def test_prediction_accuracy_loss_all_missed():
    loss = compute_prediction_accuracy_loss(confirmed=0, missed=50, surprise=0)
    assert loss == 1.0


def test_prediction_accuracy_loss_no_data_returns_zero():
    """Divide-by-zero guard: (0+0)/(0+0+0) → 0.0."""
    loss = compute_prediction_accuracy_loss(confirmed=0, missed=0, surprise=0)
    assert loss == 0.0


def test_slow_calibrator_combines_three_components():
    """Loss = 0.4*(1-event_f1) + 0.4*prediction_accuracy + 0.2*g20_drift.
    With all inputs=1.0: 0.4*(1-1)+0.4*1+0.2*1 = 0.6 (event_f1 is inverted).
    With all inputs=0.5: 0.4*0.5+0.4*0.5+0.2*0.5 = 0.5."""
    import duckdb
    calibrator = SlowCalibrator(duck_conn=duckdb.connect(":memory:"))
    total = calibrator._combine_loss(
        event_f1=1.0, prediction_accuracy=1.0, g20_drift=1.0,
    )
    assert total == pytest.approx(0.6)
    total = calibrator._combine_loss(
        event_f1=0.5, prediction_accuracy=0.5, g20_drift=0.5,
    )
    assert total == pytest.approx(0.5)


def test_slow_calibrator_event_f1_inverts_for_loss():
    """event_f1=1.0 (perfect) should contribute 0 to loss;
    event_f1=0.0 (worst) should contribute 1 × weight to loss."""
    import duckdb
    calibrator = SlowCalibrator(duck_conn=duckdb.connect(":memory:"))
    perfect = calibrator._combine_loss(event_f1=1.0, prediction_accuracy=0.0, g20_drift=0.0)
    worst = calibrator._combine_loss(event_f1=0.0, prediction_accuracy=0.0, g20_drift=0.0)
    assert perfect == pytest.approx(0.0)
    assert worst == pytest.approx(0.4)  # weight for event_f1
