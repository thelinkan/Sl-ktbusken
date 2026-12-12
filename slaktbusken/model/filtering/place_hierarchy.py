"""Place hierarchy lookup for the extended person filter."""

from __future__ import annotations

from collections import defaultdict

from slaktbusken.model.place import Place


class PlaceHierarchyIndex:
    """Parent-to-children index over places, built once."""

    def __init__(self, places: list[Place]) -> None:
        self._children: dict[str, list[str]] = defaultdict(list)
        self._known: set[str] = set()
        for place in places:
            self._known.add(place.id)
            if place.parent_place_id is not None:
                self._children[place.parent_place_id].append(place.id)

    def descendants(self, place_id: str) -> set[str]:
        """Return place_id and all its descendants.

        Returns an empty set for an unknown id. Cycle-safe: each place is
        visited once.
        """
        if place_id not in self._known:
            return set()
        visited: set[str] = set()
        stack = [place_id]
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            stack.extend(self._children.get(current, ()))
        return visited
