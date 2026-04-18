from __future__ import annotations

import uuid

import esper

from aisim.calibration.coefficients import Coefficients


class WorldState:
    """Wraps esper (v3.x module-level API) for entity-component storage.

    Each instance owns a dedicated named world context so multiple WorldState
    objects can coexist without sharing entities or components.
    """

    def __init__(self, name: str | None = None) -> None:
        self._world_name: str = name if name is not None else str(uuid.uuid4())
        esper.switch_world(self._world_name)
        self.coefficients: Coefficients = Coefficients()

    # ------------------------------------------------------------------
    # Internal helper: ensure our world context is active before any call
    # ------------------------------------------------------------------
    def _activate(self) -> None:
        if esper.current_world != self._world_name:
            esper.switch_world(self._world_name)

    def create_entity(self, *components: object, entity_id: int | None = None) -> int:
        """Create an entity. If entity_id is provided, ensures esper uses that ID."""
        self._activate()
        eid = esper.create_entity(*components)
        if entity_id is not None and eid != entity_id:
            raise RuntimeError(
                f"Entity ID mismatch: registry assigned {entity_id} but esper assigned {eid}. "
                "Entities must be created in registry order."
            )
        return eid

    def add_component(self, entity_id: int, component: object) -> None:
        self._activate()
        esper.add_component(entity_id, component)

    def get_component(self, entity_id: int, component_type: type) -> object | None:
        self._activate()
        return esper.try_component(entity_id, component_type)

    def get_entities_with(self, *component_types: type):
        """Yield (entity_id, (components...)) for entities having all given component types."""
        self._activate()
        yield from esper.get_components(*component_types)

    def iter_all_components(self):
        """Yield (eid, component) for every component on every entity in this
        WorldState's esper context. Order within an entity is insertion order."""
        self._activate()
        for eid, comp_map in list(esper._entities.items()):
            for component in list(comp_map.values()):
                yield eid, component


class EntityRegistry:
    """Bidirectional mapping between entity string names and integer IDs."""

    def __init__(self) -> None:
        self._name_to_id: dict[str, int] = {}
        self._id_to_name: dict[int, str] = {}
        self._next_id: int = 1  # esper v3.x assigns entity IDs starting at 1

    def register(self, name: str) -> int:
        if name in self._name_to_id:
            raise ValueError(f"Entity '{name}' already registered")
        entity_id = self._next_id
        self._next_id += 1
        self._name_to_id[name] = entity_id
        self._id_to_name[entity_id] = name
        return entity_id

    def id_of(self, name: str) -> int:
        if name not in self._name_to_id:
            raise KeyError(f"Unknown entity name: '{name}'")
        return self._name_to_id[name]

    def name_of(self, entity_id: int) -> str:
        if entity_id not in self._id_to_name:
            raise KeyError(f"Unknown entity ID: {entity_id}")
        return self._id_to_name[entity_id]
