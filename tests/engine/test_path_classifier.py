from __future__ import annotations

from aisim.engine.path_classifier import PathClassifier


def test_single_trades_with_routes_to_economics_and_finance():
    pc = PathClassifier()
    assert pc.domains_for(["TRADES_WITH"]) == {"economics", "finance"}


def test_allied_with_routes_to_geopolitics_and_military():
    pc = PathClassifier()
    assert pc.domains_for(["ALLIED_WITH"]) == {"geopolitics", "military"}


def test_sanctions_routes_to_economics_finance_technology():
    pc = PathClassifier()
    assert pc.domains_for(["SANCTIONS"]) == {
        "economics", "finance", "technology",
    }


def test_mixed_path_is_union():
    pc = PathClassifier()
    assert pc.domains_for(["TRADES_WITH", "SUPPLIES"]) == {
        "economics", "finance", "energy", "technology",
    }


def test_unknown_edge_type_yields_empty():
    pc = PathClassifier()
    assert pc.domains_for(["UNKNOWN_EDGE"]) == set()


def test_empty_path_yields_empty():
    pc = PathClassifier()
    assert pc.domains_for([]) == set()


def test_relevant_edge_types_for_single_domain():
    pc = PathClassifier()
    # economics participates in: TRADES_WITH, SUPPLIES, SANCTIONS
    assert pc.relevant_edge_types({"economics"}) == sorted([
        "TRADES_WITH", "SUPPLIES", "SANCTIONS",
    ])


def test_relevant_edge_types_for_multiple_domains():
    pc = PathClassifier()
    # economics + military:
    #   TRADES_WITH, SUPPLIES, SANCTIONS (from economics)
    #   ALLIED_WITH, RIVALS, BORDERS (from military)
    assert pc.relevant_edge_types({"economics", "military"}) == sorted([
        "TRADES_WITH", "SUPPLIES", "SANCTIONS",
        "ALLIED_WITH", "RIVALS", "BORDERS",
    ])


def test_relevant_edge_types_empty():
    pc = PathClassifier()
    assert pc.relevant_edge_types(set()) == []


def test_relevant_edge_types_unknown_domain():
    pc = PathClassifier()
    assert pc.relevant_edge_types({"nonexistent"}) == []
