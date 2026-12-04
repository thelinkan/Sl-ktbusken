"""Tests for EvaluationContext memoisation and lookups (extend-filter, task 3.8)."""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.event import Event, Participant
from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.filtering import evaluator as evaluator_module
from slaktbusken.model.filtering import relationship_traversal as rt
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.place_hierarchy import PlaceHierarchyIndex
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData

BIO = rt.parentage_types_for()
ALL_TYPES = rt.parentage_types_for(include_adoptive=True, include_foster=True)

PERSON_IDS = ["p0", "p1", "p2", "p3", "p4"]
PLACE_IDS = ["pl0", "pl1", "pl2", "pl3"]


def _person(pid: str) -> Person:
    return Person(id=pid, sex="unknown", names=[Name(type="birth", given=pid, surname="S")])


def _event(eid: str, *person_ids: str, type_: str = "birth") -> Event:
    return Event(
        id=eid,
        type=type_,
        participants=[Participant(person_id=p, role="principal") for p in person_ids],
    )


def _chain_project() -> ProjectData:
    """Persons p0..p4 as a parent chain (p(i+1) is the child of p(i)); places a chain."""
    data = ProjectData()
    data.persons = [_person(p) for p in PERSON_IDS]
    data.families = [
        Family(
            id=f"f{i}",
            partners=[FamilyPartner(person_id=PERSON_IDS[i], role="partner")],
            children=[PERSON_IDS[i + 1]],
            parent_child_links=[ParentChildLink(PERSON_IDS[i + 1], PERSON_IDS[i], "biological")],
        )
        for i in range(len(PERSON_IDS) - 1)
    ]
    data.places = [
        Place(id=pl, type="ort", name=pl, parent_place_id=PLACE_IDS[i - 1] if i else None)
        for i, pl in enumerate(PLACE_IDS)
    ]
    return data


# ---------------------------------------------------------------------------
# Property 23
# ---------------------------------------------------------------------------

_hop_kinds = ["biological_parents", "children", "partners", "siblings", "biological_siblings"]

_requests = st.one_of(
    st.tuples(st.just("place"), st.sampled_from([*PLACE_IDS, "ghost"])),
    st.tuples(
        st.sampled_from(["ancestors", "descendants"]),
        st.sampled_from([*PERSON_IDS, "ghost"]),
        st.sampled_from([BIO, ALL_TYPES]),
    ),
    st.tuples(st.sampled_from(_hop_kinds), st.sampled_from([*PERSON_IDS, "ghost"])),
)


@settings(max_examples=100, deadline=None)
@given(requests=st.lists(_requests, min_size=1, max_size=60))
def test_repeated_references_computed_once_per_evaluation(requests) -> None:
    """Feature: extend-filter, Property 23: Repeated references to the same place or relationship are computed once per evaluation

    **Validates: Requirements 22.5**
    """
    data = _chain_project()
    calls: Counter[tuple[Any, ...]] = Counter()
    builds: Counter[str] = Counter()

    originals: dict[str, Any] = {}
    with pytest.MonkeyPatch.context() as mp:
        # Place descendants and index construction.
        original_descendants = PlaceHierarchyIndex.descendants

        def spy_descendants(self, place_id):
            calls[("place_descendants", place_id)] += 1
            return original_descendants(self, place_id)

        class CountingIndex(PlaceHierarchyIndex):
            def __init__(self, *args, **kwargs):
                builds["place_index"] += 1
                super().__init__(*args, **kwargs)

        mp.setattr(PlaceHierarchyIndex, "descendants", spy_descendants)
        mp.setattr(evaluator_module, "PlaceHierarchyIndex", CountingIndex)

        # Graph construction.
        original_build = evaluator_module.build_relationship_graph

        def spy_build(project):
            builds["graph"] += 1
            return original_build(project)

        mp.setattr(evaluator_module, "build_relationship_graph", spy_build)

        # Traversals and one-hop functions.
        original_traverse = rt.traverse

        def spy_traverse(graph, start, direction, parentage_types):
            calls[("traverse", start, direction, parentage_types)] += 1
            return original_traverse(graph, start, direction, parentage_types)

        mp.setattr(rt, "traverse", spy_traverse)
        for kind in _hop_kinds:
            originals[kind] = getattr(rt, kind)

            def make_spy(name):
                def spy(graph, person_id):
                    calls[(name, person_id)] += 1
                    return originals[name](graph, person_id)

                return spy

            mp.setattr(rt, kind, make_spy(kind))

        ctx = EvaluationContext(data)
        expected: set[tuple[Any, ...]] = set()
        for request in requests:
            kind = request[0]
            if kind == "place":
                ctx.place_descendants(request[1])
                expected.add(("place_descendants", request[1]))
            elif kind in ("ancestors", "descendants"):
                _, pid, types = request
                getattr(ctx, kind)(pid, types)
                if pid in PERSON_IDS:
                    direction = rt.ANCESTORS if kind == "ancestors" else rt.DESCENDANTS
                    expected.add(("traverse", pid, direction, types))
            else:
                getattr(ctx, kind)(request[1])
                if request[1] in PERSON_IDS:
                    expected.add((kind, request[1]))

    # Each distinct expansion/traversal ran exactly once; none ran twice.
    assert max(calls.values(), default=0) <= 1
    assert set(calls) == expected
    # Shared structures are built at most once, and only when needed.
    assert builds["graph"] <= 1
    assert builds["place_index"] <= 1
    needs_graph = any(key[0] != "place_descendants" for key in expected)
    needs_places = any(key[0] == "place_descendants" for key in expected)
    assert builds["graph"] == int(needs_graph)
    assert builds["place_index"] == int(needs_places)


def test_graph_and_place_index_are_built_once() -> None:
    ctx = EvaluationContext(_chain_project())
    assert ctx.graph is ctx.graph
    assert ctx.place_index is ctx.place_index
    assert ctx.research_index() is ctx.research_index()


# ---------------------------------------------------------------------------
# person_events
# ---------------------------------------------------------------------------


def test_person_events_participants_and_family_events_in_project_order() -> None:
    data = ProjectData()
    data.persons = [_person("a"), _person("b")]
    data.events = [
        _event("e1", "a"),
        _event("e2", "b"),
        _event("e3", "a", "b", type_="marriage"),
        _event("e4", "a", type_="death"),
    ]
    data.families = [
        Family(
            id="f1",
            partners=[FamilyPartner("a", "partner"), FamilyPartner("b", "partner")],
            children=[],
            # Family lists e4 before e3 and repeats e3; project order must win.
            event_ids=["e4", "e3", "e3", "missing"],
        )
    ]
    ctx = EvaluationContext(data)
    assert [e.id for e in ctx.person_events("a")] == ["e1", "e3", "e4"]
    assert [e.id for e in ctx.person_events("b")] == ["e2", "e3", "e4"]


def test_person_events_deduplicates_repeated_participant_and_event_id() -> None:
    data = ProjectData()
    data.persons = [_person("a")]
    data.events = [_event("e1", "a", "a"), _event("e1", "a")]
    data.families = [
        Family(
            id="f1",
            partners=[FamilyPartner("a", "partner")],
            children=[],
            event_ids=["e1"],
        )
    ]
    assert [e.id for e in EvaluationContext(data).person_events("a")] == ["e1"]


def test_person_events_unknown_person_is_empty() -> None:
    ctx = EvaluationContext(_chain_project())
    assert ctx.person_events("ghost") == []


# ---------------------------------------------------------------------------
# Unresolvable ids, isolation, immutability
# ---------------------------------------------------------------------------


def test_unresolvable_ids_return_empty_sets() -> None:
    ctx = EvaluationContext(_chain_project())
    assert ctx.ancestors("ghost", BIO) == set()
    assert ctx.descendants("ghost", BIO) == set()
    assert ctx.biological_parents("ghost") == set()
    assert ctx.children("ghost") == set()
    assert ctx.partners("ghost") == set()
    assert ctx.siblings("ghost") == set()
    assert ctx.biological_siblings("ghost") == set()
    assert ctx.place_descendants("ghost") == set()
    assert ctx.dna_profile_ids("ghost") == set()


def test_known_lookups_resolve() -> None:
    ctx = EvaluationContext(_chain_project())
    assert ctx.ancestors("p2", BIO) == {"p0", "p1", "p2"}
    assert ctx.descendants("p2", BIO) == {"p2", "p3", "p4"}
    assert ctx.place_descendants("pl1") == {"pl1", "pl2", "pl3"}


def test_separate_contexts_do_not_share_state() -> None:
    data = _chain_project()
    first = EvaluationContext(data)
    assert first.place_descendants("pl0") == set(PLACE_IDS)
    assert first.person_events("p0") == []
    assert first.ancestors("p4", BIO) == set(PERSON_IDS)

    # Change the live data; a new context sees it, the old one stays memoised.
    data.places.append(Place(id="pl4", type="ort", name="pl4", parent_place_id="pl3"))
    data.events.append(_event("e1", "p0"))
    second = EvaluationContext(data)
    assert second is not first
    assert "pl4" in second.place_descendants("pl0")
    assert [e.id for e in second.person_events("p0")] == ["e1"]
    assert "pl4" not in first.place_descendants("pl0")
    assert first.person_events("p0") == []


def test_evaluation_does_not_mutate_project_data() -> None:
    data = _chain_project()
    data.events = [_event("e1", "p0"), _event("e2", "p1")]
    snapshot = repr(
        (data.persons, data.families, data.events, data.places, data.dna_profiles, data.dna_matches)
    )
    ctx = EvaluationContext(data)
    ctx.person_events("p0")
    ctx.place_descendants("pl0")
    ctx.ancestors("p4", BIO)
    ctx.descendants("p0", ALL_TYPES)
    for hop in (
        ctx.biological_parents,
        ctx.children,
        ctx.partners,
        ctx.siblings,
        ctx.biological_siblings,
    ):
        hop("p2")
    ctx.dna_profile_ids("p0")
    ctx.dna_match_persons("p0")
    ctx.research_index()
    after = repr(
        (data.persons, data.families, data.events, data.places, data.dna_profiles, data.dna_matches)
    )
    assert after == snapshot
