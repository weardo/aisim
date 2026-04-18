"""Tests for Phase 6 evolution-loop public API wrappers."""

from __future__ import annotations


def test_api_exposes_match_predictions():
    from aisim.api import match_predictions
    assert callable(match_predictions)


def test_api_exposes_recalibrate():
    from aisim.api import recalibrate
    assert callable(recalibrate)


def test_api_exposes_evolution_status():
    from aisim.api import evolution_status
    assert callable(evolution_status)


def test_evolution_status_returns_counts():
    """With a fresh duckdb, all counts should be zero."""
    import duckdb
    from aisim.api import evolution_status
    from aisim.evolution.fast_learner import FastLearner
    duck = duckdb.connect(":memory:")
    FastLearner(duck_conn=duck)
    status = evolution_status(duck)
    assert status["total_confirmed"] == 0
    assert status["total_missed"] == 0
