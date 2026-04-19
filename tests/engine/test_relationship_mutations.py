from __future__ import annotations

"""Tests for relationship mutation handlers."""

from unittest.mock import MagicMock, call

import pytest

from aisim.engine.relationship_mutations import (
    RELATIONSHIP_MUTATION_HANDLERS,
    SEVERITY_TO_DELTA,
    apply_mutation,
    on_alliance_formed,
    on_ceasefire,
    on_sanction_imposed,
    on_sanctions_lifted,
    on_trade_deal_signed,
    on_war_declared,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeEvent:
    """Minimal SimEvent stand-in for unit tests."""

    def __init__(
        self,
        event_type: str,
        source,
        target,
        payload: dict,
        time: float = 1.0,
    ):
        self.event_type = event_type
        self.source = source
        self.target = target
        self.payload = payload
        self.time = time
        self.event_id = None


def _mock_world():
    """Return a (world, graph) pair where world.graph is a MagicMock."""
    w = MagicMock()
    g = MagicMock()
    w.graph = g
    return w, g


# ---------------------------------------------------------------------------
# on_sanction_imposed
# ---------------------------------------------------------------------------


def test_sanction_imposed_calls_upsert_for_sanctions():
    w, g = _mock_world()
    ev = _FakeEvent("sanction_imposed", 1, 2, {"severity": "heavy"})
    on_sanction_imposed(ev, w)

    g.upsert_relationship.assert_called_once()
    args, kwargs = g.upsert_relationship.call_args
    assert args[:3] == (1, 2, "SANCTIONS")
    assert kwargs["strength_delta"] == pytest.approx(SEVERITY_TO_DELTA["heavy"])
    assert kwargs["tick"] == 1.0


def test_sanction_imposed_attenuates_trade():
    w, g = _mock_world()
    ev = _FakeEvent("sanction_imposed", 1, 2, {"severity": "heavy"})
    on_sanction_imposed(ev, w)

    g.attenuate_relationship.assert_called_once()
    args, kwargs = g.attenuate_relationship.call_args
    assert args[:3] == (1, 2, "TRADES_WITH")
    expected_factor = max(0.0, 1.0 - SEVERITY_TO_DELTA["heavy"] * 0.6)
    assert kwargs["factor"] == pytest.approx(expected_factor)


def test_sanction_imposed_moderate_severity():
    w, g = _mock_world()
    ev = _FakeEvent("sanction_imposed", 3, 4, {"severity": "moderate"})
    on_sanction_imposed(ev, w)
    args, kwargs = g.upsert_relationship.call_args
    assert kwargs["strength_delta"] == pytest.approx(0.5)


def test_sanction_imposed_missing_source_noop():
    w, g = _mock_world()
    ev = _FakeEvent("sanction_imposed", None, 2, {})
    on_sanction_imposed(ev, w)
    g.upsert_relationship.assert_not_called()
    g.attenuate_relationship.assert_not_called()


def test_sanction_imposed_missing_target_noop():
    w, g = _mock_world()
    ev = _FakeEvent("sanction_imposed", 1, None, {})
    on_sanction_imposed(ev, w)
    g.upsert_relationship.assert_not_called()


# ---------------------------------------------------------------------------
# on_sanctions_lifted
# ---------------------------------------------------------------------------


def test_sanctions_lifted_attenuates_sanctions_to_20_percent():
    w, g = _mock_world()
    ev = _FakeEvent("sanctions_lifted", 1, 2, {})
    on_sanctions_lifted(ev, w)

    g.attenuate_relationship.assert_called_once()
    args, kwargs = g.attenuate_relationship.call_args
    assert args[:3] == (1, 2, "SANCTIONS")
    assert kwargs["factor"] == pytest.approx(0.2)


def test_sanctions_lifted_restores_trade():
    w, g = _mock_world()
    ev = _FakeEvent("sanctions_lifted", 1, 2, {})
    on_sanctions_lifted(ev, w)

    g.upsert_relationship.assert_called_once()
    args, kwargs = g.upsert_relationship.call_args
    assert args[:3] == (1, 2, "TRADES_WITH")
    assert kwargs["strength_delta"] == pytest.approx(0.3)
    assert kwargs["ceiling"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# on_war_declared
# ---------------------------------------------------------------------------


def test_war_declared_attenuates_trade_to_20_percent():
    w, g = _mock_world()
    ev = _FakeEvent("war_declared", 1, 2, {})
    on_war_declared(ev, w)

    g.attenuate_relationship.assert_any_call(
        1, 2, "TRADES_WITH", factor=0.2, tick=1.0
    )


def test_war_declared_severs_alliance():
    w, g = _mock_world()
    ev = _FakeEvent("war_declared", 1, 2, {})
    on_war_declared(ev, w)

    g.set_relationship_strength.assert_any_call(
        1, 2, "ALLIED_WITH", to_strength=0.0, tick=1.0
    )


def test_war_declared_spikes_rivals():
    w, g = _mock_world()
    ev = _FakeEvent("war_declared", 1, 2, {})
    on_war_declared(ev, w)

    upsert_calls = [c for c in g.upsert_relationship.call_args_list]
    rivals_calls = [c for c in upsert_calls if c[0][:3] == (1, 2, "RIVALS")]
    assert len(rivals_calls) == 1
    assert rivals_calls[0][1]["strength_delta"] == pytest.approx(0.8)


def test_war_declared_missing_source_noop():
    w, g = _mock_world()
    ev = _FakeEvent("war_declared", None, 2, {})
    on_war_declared(ev, w)
    g.attenuate_relationship.assert_not_called()
    g.set_relationship_strength.assert_not_called()
    g.upsert_relationship.assert_not_called()


# ---------------------------------------------------------------------------
# on_ceasefire
# ---------------------------------------------------------------------------


def test_ceasefire_softens_rivals_to_40_percent():
    w, g = _mock_world()
    ev = _FakeEvent("ceasefire", 1, 2, {})
    on_ceasefire(ev, w)

    g.attenuate_relationship.assert_any_call(
        1, 2, "RIVALS", factor=0.4, tick=1.0
    )


def test_ceasefire_restores_partial_trade():
    w, g = _mock_world()
    ev = _FakeEvent("ceasefire", 1, 2, {})
    on_ceasefire(ev, w)

    calls = [c for c in g.upsert_relationship.call_args_list
             if c[0][:3] == (1, 2, "TRADES_WITH")]
    assert len(calls) == 1
    assert calls[0][1]["strength_delta"] == pytest.approx(0.2)
    assert calls[0][1]["ceiling"] == pytest.approx(0.6)


# ---------------------------------------------------------------------------
# on_alliance_formed
# ---------------------------------------------------------------------------


def test_alliance_formed_strengthens_allied_with():
    w, g = _mock_world()
    ev = _FakeEvent("alliance_formed", 1, 2, {"severity": "heavy"})
    on_alliance_formed(ev, w)

    calls = [c for c in g.upsert_relationship.call_args_list
             if c[0][:3] == (1, 2, "ALLIED_WITH")]
    assert len(calls) == 1
    assert calls[0][1]["strength_delta"] == pytest.approx(SEVERITY_TO_DELTA["heavy"])


def test_alliance_formed_reduces_rivals():
    w, g = _mock_world()
    ev = _FakeEvent("alliance_formed", 1, 2, {"severity": "moderate"})
    on_alliance_formed(ev, w)

    g.attenuate_relationship.assert_any_call(
        1, 2, "RIVALS", factor=0.6, tick=1.0
    )


# ---------------------------------------------------------------------------
# on_trade_deal_signed
# ---------------------------------------------------------------------------


def test_trade_deal_signed_strengthens_trades_with():
    w, g = _mock_world()
    ev = _FakeEvent("trade_deal_signed", 1, 2, {"severity": "moderate"})
    on_trade_deal_signed(ev, w)

    g.upsert_relationship.assert_called_once()
    args, kwargs = g.upsert_relationship.call_args
    assert args[:3] == (1, 2, "TRADES_WITH")
    assert kwargs["strength_delta"] == pytest.approx(0.5 * 0.5)


# ---------------------------------------------------------------------------
# apply_mutation dispatcher
# ---------------------------------------------------------------------------


def test_apply_mutation_routes_to_correct_handler():
    w, g = _mock_world()
    ev = _FakeEvent("sanction_imposed", 1, 2, {"severity": "mild"})
    apply_mutation(ev, w)

    g.upsert_relationship.assert_called_once()
    args, _ = g.upsert_relationship.call_args
    assert args[:3] == (1, 2, "SANCTIONS")


def test_apply_mutation_noop_for_unknown_event():
    w, g = _mock_world()
    ev = _FakeEvent("totally_unknown_event", 1, 2, {})
    apply_mutation(ev, w)

    g.upsert_relationship.assert_not_called()
    g.attenuate_relationship.assert_not_called()
    g.set_relationship_strength.assert_not_called()


def test_apply_mutation_swallows_handler_exceptions():
    w, g = _mock_world()
    g.upsert_relationship.side_effect = RuntimeError("kuzu exploded")
    ev = _FakeEvent("sanction_imposed", 1, 2, {})
    # Should not propagate the RuntimeError
    apply_mutation(ev, w)


def test_apply_mutation_swallows_attenuate_exceptions():
    w, g = _mock_world()
    g.attenuate_relationship.side_effect = ValueError("bad edge")
    ev = _FakeEvent("war_declared", 1, 2, {})
    apply_mutation(ev, w)  # should not raise


# ---------------------------------------------------------------------------
# Registry completeness
# ---------------------------------------------------------------------------


def test_registry_covers_all_six_event_types():
    expected = {
        "sanction_imposed",
        "sanctions_lifted",
        "war_declared",
        "ceasefire",
        "alliance_formed",
        "trade_deal_signed",
    }
    for event_type in expected:
        assert event_type in RELATIONSHIP_MUTATION_HANDLERS, (
            f"Missing handler for '{event_type}'"
        )


def test_registry_handlers_are_callable():
    for event_type, handler in RELATIONSHIP_MUTATION_HANDLERS.items():
        assert callable(handler), f"Handler for '{event_type}' is not callable"
