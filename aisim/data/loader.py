from __future__ import annotations

import csv

from aisim.components.behavior import BehaviorProfile
from aisim.components.demographics import Demographics
from aisim.components.diplomacy import Diplomacy
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.relationships import Alliance, TradeRelationship
from aisim.components.technology import Technology
from aisim.engine.ecs import EntityRegistry, WorldState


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
                Diplomacy(),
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
            for mid in member_ids:
                diplo = world.get_component(mid, Diplomacy)
                if diplo is not None and eid not in diplo.alliances:
                    diplo.alliances.append(eid)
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
