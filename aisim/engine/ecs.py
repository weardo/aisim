import esper


class EntityRegistry:
    """Bidirectional mapping between entity string names and integer IDs."""

    def __init__(self) -> None:
        self._name_to_id: dict[str, int] = {}
        self._id_to_name: dict[int, str] = {}
        self._next_id: int = 0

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
