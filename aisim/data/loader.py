from __future__ import annotations

import csv
from typing import TYPE_CHECKING

from aisim.components.behavior import BehaviorProfile
from aisim.components.corporation import Corporation
from aisim.components.demographics import Demographics
from aisim.components.economy import Economy
from aisim.components.energy import Energy
from aisim.components.climate import Climate
from aisim.components.social import Social
from aisim.components.media import Media
from aisim.components.regulatory import Regulatory
from aisim.components.finance import Finance
from aisim.components.military import Military
from aisim.components.relationships import Alliance, TradeRelationship
from aisim.components.technology import Technology
from aisim.components.history import HistoricalContext
from aisim.engine.ecs import EntityRegistry, WorldState

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore


def load_nations(path: str, registry: EntityRegistry, world: WorldState) -> list[int]:
    entity_ids = []
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.register(row["name"])
            world.create_entity(
                Economy(
                    gdp=float(row["gdp"]), inflation=float(row["inflation"]),
                    unemployment=float(row["unemployment"]),
                    trade_balance=float(row["trade_balance"]),
                    debt_to_gdp=float(row["debt_to_gdp"]),
                ),
                entity_id=eid,
            )
            entity_ids.append(eid)
    return entity_ids


def load_trade(path: str, registry: EntityRegistry, world: WorldState) -> list[int]:
    entity_ids = []
    with open(path) as f:
        for row in csv.DictReader(f):
            a_id = registry.id_of(row["party_a"])
            b_id = registry.id_of(row["party_b"])
            name = f"{row['party_a']}_{row['party_b']}_trade"
            eid = registry.register(name)
            world.create_entity(
                TradeRelationship(
                    parties=[a_id, b_id], volume=float(row["volume"]),
                    tariff_rate=float(row["tariff_rate"]),
                    dependency_score=float(row["dependency_score"]),
                ),
                entity_id=eid,
            )
            entity_ids.append(eid)
    return entity_ids


def load_alliances(path: str, registry: EntityRegistry, world: WorldState) -> list[int]:
    entity_ids = []
    with open(path) as f:
        for row in csv.DictReader(f):
            member_names = row["members"].split(";")
            member_ids = [registry.id_of(n) for n in member_names]
            name = f"{'_'.join(member_names)}_{row['type']}_alliance"
            eid = registry.register(name)
            world.create_entity(
                Alliance(
                    members=member_ids, alliance_type=row["type"],
                    strength=float(row["strength"]),
                    binding=row["binding"].lower() == "true",
                ),
                entity_id=eid,
            )
            entity_ids.append(eid)
    return entity_ids


def load_profiles(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, BehaviorProfile(
                aggression=float(row["aggression"]),
                risk_tolerance=float(row["risk_tolerance"]),
                cooperation_bias=float(row["cooperation_bias"]),
                economic_priority=float(row["economic_priority"]),
            ))


def load_military(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Military(
                strength=float(row["strength"]),
                readiness=float(row["readiness"]),
                spending_gdp_ratio=float(row["spending_gdp_ratio"]),
                active_conflicts=int(row["active_conflicts"]),
                nuclear_capable=row["nuclear_capable"].lower() == "true",
            ))


def load_demographics(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Demographics(
                population=float(row["population"]),
                growth_rate=float(row["growth_rate"]),
                median_age=float(row["median_age"]),
                urbanization=float(row["urbanization"]),
            ))


def load_technology(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Technology(
                innovation_index=float(row["innovation_index"]),
                rd_spending_gdp=float(row["rd_spending_gdp"]),
                digital_infrastructure=float(row["digital_infrastructure"]),
                tech_workforce_ratio=float(row["tech_workforce_ratio"]),
            ))


def load_energy(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Energy(
                oil_production=float(row["oil_production"]),
                oil_reserves=float(row["oil_reserves"]),
                renewable_share=float(row["renewable_share"]),
                energy_independence=float(row["energy_independence"]),
                energy_price_index=float(row["energy_price_index"]),
            ))


def load_climate(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Climate(
                co2_emissions=float(row["co2_emissions"]),
                temperature_anomaly=float(row["temperature_anomaly"]),
                disaster_risk=float(row["disaster_risk"]),
                green_policy_score=float(row["green_policy_score"]),
            ))


def load_social(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Social(
                stability_index=float(row["stability_index"]),
                public_trust=float(row["public_trust"]),
                inequality_gini=float(row["inequality_gini"]),
                unrest_level=float(row["unrest_level"]),
            ))


def load_media(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Media(
                press_freedom=float(row["press_freedom"]),
                disinformation_level=float(row["disinformation_level"]),
                internet_penetration=float(row["internet_penetration"]),
                state_media_control=float(row["state_media_control"]),
            ))


def load_regulatory(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Regulatory(
                business_freedom=float(row["business_freedom"]),
                trade_openness=float(row["trade_openness"]),
                regulatory_quality=float(row["regulatory_quality"]),
                corruption_index=float(row["corruption_index"]),
            ))


def load_finance(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, Finance(
                interest_rate=float(row["interest_rate"]),
                exchange_rate_index=float(row["exchange_rate_index"]),
                stock_market_index=float(row["stock_market_index"]),
                foreign_reserves=float(row["foreign_reserves"]),
            ))


def load_history(path: str, registry: EntityRegistry, world: WorldState) -> None:
    with open(path) as f:
        for row in csv.DictReader(f):
            try:
                eid = registry.id_of(row["name"])
            except KeyError:
                continue

            grievances = {}
            if row.get("grievances"):
                for pair in row["grievances"].split(";"):
                    parts = pair.split(":")
                    if len(parts) == 2:
                        grievances[parts[0]] = float(parts[1])

            cultural_ties = {}
            if row.get("cultural_ties"):
                for pair in row["cultural_ties"].split(";"):
                    parts = pair.split(":")
                    if len(parts) == 2:
                        cultural_ties[parts[0]] = float(parts[1])

            world.add_component(eid, HistoricalContext(
                grievances=grievances,
                cultural_ties=cultural_ties,
                colonial_legacy=float(row.get("colonial_legacy", 0)),
                civilizational_bloc=row.get("civilizational_bloc", ""),
            ))


def load_corporations(path: str, registry: EntityRegistry, world: WorldState) -> list[int]:
    entity_ids = []
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.register(row["name"])
            world.create_entity(
                Corporation(
                    corp_type=row["type"],
                    headquarters=row["headquarters"],
                    revenue=float(row["revenue"]),
                    employees=int(row["employees"]),
                    market_cap=float(row["market_cap"]),
                    sector=row["sector"],
                    influence_score=float(row["influence_score"]),
                ),
                entity_id=eid,
            )
            entity_ids.append(eid)
    return entity_ids


# ---------------------------------------------------------------------------
# GraphStore-backed loaders (Task 11)
# ---------------------------------------------------------------------------

def load_trade_edges(
    path: str,
    registry: EntityRegistry,
    graph: "GraphStore",
) -> int:
    """Read trade.csv and insert bidirectional TRADES_WITH edges.

    Returns the number of edges created.
    """
    edges = 0
    with open(path) as f:
        for row in csv.DictReader(f):
            try:
                a_id = registry.id_of(row["party_a"])
                b_id = registry.id_of(row["party_b"])
            except KeyError:
                continue
            volume = float(row["volume"])
            tariff_rate = float(row["tariff_rate"])
            dependency_score = float(row["dependency_score"])
            # Annualize and attenuate — matches the old DependencyGraph weighting.
            weight = dependency_score / 3650.0
            sectors = row.get("sectors", "") or ""
            props = {
                "volume": volume,
                "tariff_rate": tariff_rate,
                "dependency_score": dependency_score,
                "weight": weight,
                "transfer_fn": "linear_dampened",
                "sectors": sectors,
                "created_tick": 0.0,
                "updated_tick": 0.0,
            }
            graph.add_edge("TRADES_WITH", a_id, b_id, props)
            graph.add_edge("TRADES_WITH", b_id, a_id, props)
            edges += 2
    return edges


def load_alliance_edges(
    path: str,
    registry: EntityRegistry,
    graph: "GraphStore",
) -> int:
    """Read alliances.csv and insert pairwise ALLIED_WITH edges.

    For each alliance, every ordered pair of members gets an ALLIED_WITH edge.
    Returns the number of edges created.
    """
    edges = 0
    with open(path) as f:
        for row in csv.DictReader(f):
            member_names = row["members"].split(";")
            member_ids: list[int] = []
            for name in member_names:
                try:
                    member_ids.append(registry.id_of(name))
                except KeyError:
                    continue
            alliance_type = row["type"]
            strength = float(row["strength"])
            binding = row["binding"].lower() == "true"
            for a_id in member_ids:
                for b_id in member_ids:
                    if a_id == b_id:
                        continue
                    props = {
                        "alliance_type": alliance_type,
                        "strength": strength,
                        "binding": binding,
                        "weight": strength,
                        "created_tick": 0.0,
                        "updated_tick": 0.0,
                    }
                    graph.add_edge("ALLIED_WITH", a_id, b_id, props)
                    edges += 1
    return edges


def load_history_edges(
    path: str,
    registry: EntityRegistry,
    graph: "GraphStore",
) -> int:
    """Read history.csv and insert RIVALS (immutable) + CULTURAL_TIES edges.

    Returns the number of edges created.
    """
    edges = 0
    with open(path) as f:
        for row in csv.DictReader(f):
            try:
                src_id = registry.id_of(row["name"])
            except KeyError:
                continue

            bloc = row.get("civilizational_bloc", "") or ""

            # Grievances → immutable RIVALS edges
            if row.get("grievances"):
                for pair in row["grievances"].split(";"):
                    parts = pair.split(":")
                    if len(parts) != 2:
                        continue
                    try:
                        tgt_id = registry.id_of(parts[0])
                    except KeyError:
                        continue
                    tension = float(parts[1])
                    props = {
                        "tension": tension,
                        "weight": tension,
                        "immutable": True,
                        "created_tick": 0.0,
                        "updated_tick": 0.0,
                    }
                    graph.add_edge("RIVALS", src_id, tgt_id, props)
                    edges += 1

            # Cultural ties → CULTURAL_TIES edges
            if row.get("cultural_ties"):
                for pair in row["cultural_ties"].split(";"):
                    parts = pair.split(":")
                    if len(parts) != 2:
                        continue
                    try:
                        tgt_id = registry.id_of(parts[0])
                    except KeyError:
                        continue
                    affinity = float(parts[1])
                    props = {
                        "affinity": affinity,
                        "bloc": bloc,
                        "weight": affinity,
                        "created_tick": 0.0,
                    }
                    graph.add_edge("CULTURAL_TIES", src_id, tgt_id, props)
                    edges += 1
    return edges
