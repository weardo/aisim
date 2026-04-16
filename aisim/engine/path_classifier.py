from __future__ import annotations


# Edge type → set of domain names that should be consulted.
# Sourced from Phase 3 spec Section 5, "DomainEffectResolver interface".
_EDGE_TO_DOMAINS: dict[str, frozenset[str]] = {
    "TRADES_WITH":   frozenset({"economics", "finance"}),
    "ALLIED_WITH":   frozenset({"geopolitics", "military"}),
    "SUPPLIES":      frozenset({"energy", "technology", "economics"}),
    "RIVALS":        frozenset({"geopolitics", "military", "social"}),
    "SANCTIONS":     frozenset({"economics", "finance", "technology"}),
    "CULTURAL_TIES": frozenset({"social", "media"}),
    "INFLUENCES":    frozenset({"social", "media", "geopolitics"}),
    "BORDERS":       frozenset({"geopolitics", "military", "climate"}),
}


class PathClassifier:
    """Map a sequence of edge types (a cascade path) to the set of
    domain names that should compute effects for it.

    Mixed paths get the union of each edge type's domain set. Unknown
    edge types contribute no domains. An empty path yields an empty set.
    """

    def domains_for(self, edge_types: list[str]) -> set[str]:
        result: set[str] = set()
        for edge_type in edge_types:
            result.update(_EDGE_TO_DOMAINS.get(edge_type, frozenset()))
        return result
