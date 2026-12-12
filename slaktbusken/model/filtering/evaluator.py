"""Per-evaluation context for the extended person filter.

Pure logic (no Qt). ``EvaluationContext`` holds lazily computed, memoised
lookups over a ``ProjectData`` and never mutates it. A new context is built
for every evaluation, so no state is shared between evaluations.
"""

from __future__ import annotations

from slaktbusken.model.event import Event
from slaktbusken.model.filtering import relationship_traversal as rt
from slaktbusken.model.filtering.dna_match import dna_match_person_ids
from slaktbusken.model.filtering.place_hierarchy import PlaceHierarchyIndex
from slaktbusken.model.project import ProjectData
from slaktbusken.relationship.graph_builder import (
    RelationshipGraph,
    build_relationship_graph,
)
from slaktbusken.services.research_index import ResearchIndex
from slaktbusken.services.source_stats import compute_usage_stats


class EvaluationContext:
    """Memoised lookups for one filter evaluation.

    Args:
        data: The live project. Read only.
    """

    def __init__(self, data: ProjectData) -> None:
        self._data = data
        self._graph: RelationshipGraph | None = None
        self._place_index: PlaceHierarchyIndex | None = None
        self._research_index: ResearchIndex | None = None
        self._known_person_ids: set[str] | None = None
        self._event_positions: dict[str, dict[str, int]] | None = None
        self._events: list[Event] = []
        self._person_events: dict[str, list[Event]] = {}
        self._place_descendants: dict[str, set[str]] = {}
        self._traversals: dict[tuple[str, str, frozenset[str]], set[str]] = {}
        self._one_hop: dict[tuple[str, str], set[str]] = {}
        self._dna_profile_ids: dict[str, set[str]] = {}
        self._dna_match_persons: dict[str, set[str]] = {}
        self._source_person_ids: dict[str, set[str]] = {}

    @property
    def data(self) -> ProjectData:
        """The live project (read only)."""
        return self._data

    # -- lazily built shared structures ---------------------------------

    @property
    def graph(self) -> RelationshipGraph:
        """The relationship graph, built once."""
        if self._graph is None:
            self._graph = build_relationship_graph(self._data)
        return self._graph

    @property
    def place_index(self) -> PlaceHierarchyIndex:
        """The place hierarchy index, built once."""
        if self._place_index is None:
            self._place_index = PlaceHierarchyIndex(self._data.places)
        return self._place_index

    @property
    def known_person_ids(self) -> set[str]:
        """Ids of persons that exist in the project."""
        if self._known_person_ids is None:
            self._known_person_ids = {p.id for p in self._data.persons}
        return self._known_person_ids

    def research_index(self) -> ResearchIndex:
        """The research index, built once."""
        if self._research_index is None:
            self._research_index = ResearchIndex(self._data)
        return self._research_index

    # -- events ---------------------------------------------------------

    def _build_event_positions(self) -> dict[str, dict[str, int]]:
        """Map person id to ``{event id: project position}`` in one pass."""
        events = self._data.events
        self._events = events
        position_by_id: dict[str, int] = {}
        positions: dict[str, dict[str, int]] = {}
        for index, event in enumerate(events):
            if event.id in position_by_id:
                continue
            position_by_id[event.id] = index
            for participant in event.participants:
                positions.setdefault(participant.person_id, {})[event.id] = index
        for family in self._data.families:
            for event_id in family.event_ids:
                index = position_by_id.get(event_id)
                if index is None:
                    continue
                for partner in family.partners:
                    positions.setdefault(partner.person_id, {})[event_id] = index
        return positions

    def person_events(self, person_id: str) -> list[Event]:
        """Events of a person in project order, deduplicated by event id.

        Includes events where the person participates (any role) and events of
        families where the person is a partner. Unknown ids give an empty list.
        """
        cached = self._person_events.get(person_id)
        if cached is not None:
            return cached
        if self._event_positions is None:
            self._event_positions = self._build_event_positions()
        found = self._event_positions.get(person_id, {})
        result = [self._events[i] for i in sorted(found.values())]
        self._person_events[person_id] = result
        return result

    # -- places ---------------------------------------------------------

    def place_descendants(self, place_id: str) -> set[str]:
        """The place and all its descendants; empty for an unknown id."""
        cached = self._place_descendants.get(place_id)
        if cached is None:
            cached = self.place_index.descendants(place_id)
            self._place_descendants[place_id] = cached
        return cached

    # -- relationships --------------------------------------------------

    def _traverse(
        self, person_id: str, direction: str, parentage_types: frozenset[str]
    ) -> set[str]:
        key = (person_id, direction, parentage_types)
        cached = self._traversals.get(key)
        if cached is None:
            if person_id not in self.known_person_ids:
                cached = set()
            else:
                cached = rt.traverse(self.graph, person_id, direction, parentage_types)
            self._traversals[key] = cached
        return cached

    def ancestors(self, person_id: str, parentage_types: frozenset[str]) -> set[str]:
        """Start-inclusive ancestors; empty for an unresolvable id."""
        return self._traverse(person_id, rt.ANCESTORS, parentage_types)

    def descendants(self, person_id: str, parentage_types: frozenset[str]) -> set[str]:
        """Start-inclusive descendants; empty for an unresolvable id."""
        return self._traverse(person_id, rt.DESCENDANTS, parentage_types)

    def _hop(self, kind: str, person_id: str) -> set[str]:
        key = (kind, person_id)
        cached = self._one_hop.get(key)
        if cached is None:
            if person_id not in self.known_person_ids:
                cached = set()
            else:
                func = {
                    "biological_parents": rt.biological_parents,
                    "children": rt.children,
                    "partners": rt.partners,
                    "siblings": rt.siblings,
                    "biological_siblings": rt.biological_siblings,
                }[kind]
                cached = func(self.graph, person_id)
            self._one_hop[key] = cached
        return cached

    def biological_parents(self, person_id: str) -> set[str]:
        """Distinct biological parents of the person."""
        return self._hop("biological_parents", person_id)

    def children(self, person_id: str) -> set[str]:
        """Distinct children of the person, any parentage type."""
        return self._hop("children", person_id)

    def partners(self, person_id: str) -> set[str]:
        """Distinct partners of the person."""
        return self._hop("partners", person_id)

    def siblings(self, person_id: str) -> set[str]:
        """Persons sharing at least one parent with the person."""
        return self._hop("siblings", person_id)

    def biological_siblings(self, person_id: str) -> set[str]:
        """Persons sharing a parent that is biological for both."""
        return self._hop("biological_siblings", person_id)

    # -- sources --------------------------------------------------------

    def source_person_ids(self, source_id: str) -> set[str]:
        """Person ids reported by ``compute_usage_stats``; empty for an unknown source."""
        cached = self._source_person_ids.get(source_id)
        if cached is None:
            if any(s.id == source_id for s in self._data.sources):
                stats = compute_usage_stats(
                    source_id, self._data.events, self._data.residences
                )
                cached = set(stats.person_ids)
            else:
                cached = set()
            self._source_person_ids[source_id] = cached
        return cached

    # -- DNA ------------------------------------------------------------

    def dna_profile_ids(self, person_id: str) -> set[str]:
        """Ids of the DNA profiles that belong to the person."""
        cached = self._dna_profile_ids.get(person_id)
        if cached is None:
            cached = {
                p.id for p in self._data.dna_profiles if p.person_id == person_id
            }
            self._dna_profile_ids[person_id] = cached
        return cached

    def dna_match_persons(self, person_id: str) -> set[str]:
        """The person plus everyone sharing a DNA match with them."""
        cached = self._dna_match_persons.get(person_id)
        if cached is None:
            cached = dna_match_person_ids(
                person_id, self._data.dna_profiles, self._data.dna_matches
            )
            self._dna_match_persons[person_id] = cached
        return cached
