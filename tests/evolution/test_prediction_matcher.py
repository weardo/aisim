from __future__ import annotations

from datetime import date

import duckdb
import pytest

from aisim.engine.graph_store import GraphStore
from aisim.evolution.gdelt_archive import ArchivedEvent
from aisim.evolution.impact_table import ImpactTable
from aisim.evolution.prediction_matcher import PredictionMatcher


def _observation(event_type="sanction_imposed", source_eid=0, target_eid=1,
                 tick=15.0, goldstein=-7.0, num_mentions=20):
    return ArchivedEvent(
        event_id=f"obs_{event_type}_{tick}",
        date=date(2026, 1, 15),
        cameo_code="172",
        aisim_event_type=event_type,
        source_country="USA",
        target_country="RUS",
        source_eid=source_eid,
        target_eid=target_eid,
        goldstein=goldstein,
        num_mentions=num_mentions,
        avg_tone=-4.0,
        source_url="https://example.com/x",
    )


def _seed_graph_with_prediction(target_eid=1, component="Economy",
                                field="gdp", impact=-1e9, tick=10.0,
                                pending_until=40.0):
    g = GraphStore.create_temp(prefix="aisim_match_")
    g.add_entity(0, "A", "country")
    g.add_entity(1, "B", "country")
    pred_event_id = g.create_event(
        event_type="sanction_imposed", tick=tick, severity="m",
        source_eid=0, target_eid=target_eid,
        origin="scenario", payload="{}",
    )
    g.bulk_create_predictions([{
        "source_event_id": pred_event_id,
        "target_eid": target_eid,
        "component": component, "field": field, "impact": impact,
        "horizon_days": 30, "confidence": 0.7,
        "path_signature": "SANCTIONS",
        "created_tick": tick, "pending_until_tick": pending_until,
    }])
    return g


def test_observation_matches_pending_prediction():
    g = _seed_graph_with_prediction()
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        obs = _observation(tick=15.0)
        report = matcher.match(
            observations=[obs], current_tick=20.0,
        )
        assert len(report.confirmed) == 1
        assert report.confirmed[0].observation.event_id == "obs_sanction_imposed_15.0"
    finally:
        g.close()


def test_prediction_past_horizon_is_missed():
    g = _seed_graph_with_prediction(pending_until=20.0)
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        report = matcher.match(observations=[], current_tick=25.0)
        assert len(report.missed) == 1
    finally:
        g.close()


def test_observation_with_no_matching_prediction_is_surprise():
    g = GraphStore.create_temp(prefix="aisim_surprise_")
    g.add_entity(0, "A", "country"); g.add_entity(1, "B", "country")
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        report = matcher.match(
            observations=[_observation(tick=5.0)],
            current_tick=10.0,
        )
        assert len(report.surprise) == 1
        assert len(report.confirmed) == 0
    finally:
        g.close()


def test_match_threshold_rejects_weak_correspondence():
    g = _seed_graph_with_prediction(component="Climate", field="emissions")
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        obs = _observation(goldstein=-1.0, num_mentions=1)
        report = matcher.match(observations=[obs], current_tick=15.0)
        assert len(report.confirmed) == 0
    finally:
        g.close()


def test_match_writes_confirmed_by_edges_to_kuzu():
    g = _seed_graph_with_prediction()
    duck = duckdb.connect(":memory:")
    try:
        table = ImpactTable(duck_conn=duck)
        matcher = PredictionMatcher(graph=g, impact_table=table)
        matcher.match(
            observations=[_observation(tick=15.0)],
            current_tick=20.0,
        )
        count = int(g._conn.execute(
            "MATCH (:Prediction)-[r:CONFIRMED_BY]->(:Event) RETURN COUNT(r)"
        ).get_next()[0])
        assert count >= 1
    finally:
        g.close()
