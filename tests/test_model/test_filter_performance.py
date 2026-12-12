"""Speed of the extended person filter on a large project (Req 22.10, 22.11, 25.9).

The design (Performance test) sets a limit of 1,000 ms for evaluating a filter
with three Event_Conditions, an Ancestor_Filter and a Descendant_Filter on a
project of 3,500 persons and about 16,000 events. The measured time is printed
and recorded with ``record_property``. Run with ``-s`` to see the lines.
"""

from __future__ import annotations

import time
from collections import defaultdict

import pytest

from slaktbusken.model.event import DateValue, Event, Participant
from slaktbusken.model.filtering.event_condition import (
    CONDITION_HAS,
    CONDITION_MISSING,
    CONDITION_MULTIPLE,
    EventCondition,
)
from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import FilterModel
from slaktbusken.model.person import Name, Person
from tests.benchmarks.synthetic_project import generate_project

LIMIT_MS = 1000.0
PERSONS = 3500


@pytest.fixture(scope="module")
def data():
    project = generate_project(persons=PERSONS, candidates=10)
    assert len(project.persons) >= 3500
    assert len(project.events) >= 16000
    return project


def _relations(data):
    """parent -> children over every parent_child_link (test-side oracle)."""
    children = defaultdict(set)
    parents = defaultdict(set)
    for family in data.families:
        for link in family.parent_child_links:
            children[link.parent_id].add(link.child_id)
            parents[link.child_id].add(link.parent_id)
    return children, parents


def _closure(start, graph):
    seen, stack = set(), [start]
    while stack:
        for nxt in graph.get(stack.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


@pytest.fixture(scope="module")
def roots(data):
    """A person with a large ancestor tree and one with a large descendant tree."""
    children, parents = _relations(data)
    ancestor_root = max(
        (p.id for p in data.persons), key=lambda pid: len(_closure(pid, parents))
    )
    # Root the descendant filter at an ancestor of the first root, so the two
    # filters overlap and the combined result is not trivially empty.
    descendant_root = max(
        _closure(ancestor_root, parents), key=lambda pid: len(_closure(pid, children))
    )
    # The generator gives married-in spouses no ancestry, so the largest ancestor
    # tree has only about 6 persons at 3,500 persons.
    assert len(_closure(ancestor_root, parents)) >= 5
    assert len(_closure(descendant_root, children)) >= 50
    return ancestor_root, descendant_root


def _event_conditions() -> list[EventCondition]:
    return [
        # born 1800-1900 with a missing source
        EventCondition(
            condition_type=CONDITION_HAS, event_type="birth",
            date_from="1800", date_to="1900", source_option="missing",
        ),
        # no burial event
        EventCondition(condition_type=CONDITION_MISSING, event_type="burial"),
        # more than one flytt
        EventCondition(condition_type=CONDITION_MULTIPLE, event_type="flytt"),
    ]


def _full_model(roots) -> FilterModel:
    ancestor_root, descendant_root = roots
    model = FilterModel()
    model.events_places.conditions = _event_conditions()
    model.relationships.ancestor_filter.person_id = ancestor_root
    model.relationships.descendant_filter.person_id = descendant_root
    model.general.surname = "son"  # general text filter
    return model


def _timed(data, model):
    start = time.perf_counter()
    result = FilterEvaluator.evaluate(data, model)
    return result, (time.perf_counter() - start) * 1000.0


def _fingerprint(data):
    return (
        len(data.persons), len(data.events), len(data.families), len(data.dna_profiles),
        len(data.dna_matches), len(data.research_cases),
        hash(tuple((p.id, tuple((n.given, n.surname) for n in p.names)) for p in data.persons)),
        hash(tuple((e.id, e.type, e.date.value if e.date else None, len(e.participants))
                   for e in data.events)),
        hash(tuple((f.id, tuple(f.children), len(f.parent_child_links)) for f in data.families)),
    )


def test_dataset_has_the_structures_the_filter_needs(data) -> None:
    assert data.families and any(f.parent_child_links for f in data.families)
    assert len({p.parent_place_id for p in data.places if p.parent_place_id}) > 1
    assert data.sources
    assert data.dna_profiles and data.dna_matches
    assert data.research_cases


def test_full_filter_is_fast(data, roots, record_property) -> None:
    model = _full_model(roots)
    FilterEvaluator.evaluate(data, model)  # warm up imports and the date parse cache
    result, elapsed_ms = _timed(data, model)
    record_property("filter_evaluate_ms", round(elapsed_ms, 1))
    print(f"\nfilter evaluate ({len(data.persons)} persons, {len(data.events)} events): "
          f"{elapsed_ms:.1f} ms, {len(result)} matches")
    assert elapsed_ms < LIMIT_MS, f"filter took {elapsed_ms:.0f} ms (limit {LIMIT_MS:.0f} ms)"


def test_full_filter_without_early_exit_is_fast(data, roots, record_property) -> None:
    """Loose event conditions, so every tab runs on a non-empty candidate set."""
    model = _full_model(roots)
    model.general.surname = ""
    model.events_places.conditions = [
        EventCondition(condition_type=CONDITION_HAS, event_type="birth", source_option="all"),
        EventCondition(condition_type=CONDITION_MISSING, event_type="adoption"),
        EventCondition(condition_type=CONDITION_MULTIPLE, event_type="all"),
    ]
    model.general.notes = ""
    result, elapsed_ms = _timed(data, model)
    record_property("filter_evaluate_all_tabs_ms", round(elapsed_ms, 1))
    print(f"\nfilter evaluate, all stages run: {elapsed_ms:.1f} ms, {len(result)} matches")
    assert result
    assert elapsed_ms < LIMIT_MS


def test_three_event_conditions_alone_are_fast(data, record_property) -> None:
    model = FilterModel()
    model.events_places.conditions = _event_conditions()
    result, elapsed_ms = _timed(data, model)
    record_property("event_conditions_ms", round(elapsed_ms, 1))
    print(f"\nthree event conditions: {elapsed_ms:.1f} ms, {len(result)} matches")
    assert result
    assert elapsed_ms < LIMIT_MS


def test_many_event_conditions_are_fast(data, record_property) -> None:
    model = FilterModel()
    model.events_places.conditions = [
        EventCondition(condition_type=CONDITION_HAS, event_type=t, source_option="all")
        for t in ("birth", "baptism", "burial", "flytt", "death") for _ in range(4)
    ]
    assert len(model.events_places.conditions) == 20
    _, elapsed_ms = _timed(data, model)
    record_property("twenty_event_conditions_ms", round(elapsed_ms, 1))
    print(f"\ntwenty event conditions: {elapsed_ms:.1f} ms")
    assert elapsed_ms < LIMIT_MS


def test_large_ancestor_and_descendant_trees_are_fast(data, roots, record_property) -> None:
    children, parents = _relations(data)
    ancestor_root, descendant_root = roots
    model = FilterModel()
    model.relationships.ancestor_filter.person_id = ancestor_root
    model.relationships.ancestor_filter.include_adoptive = True
    model.relationships.ancestor_filter.include_foster = True
    model.relationships.descendant_filter.person_id = descendant_root
    model.relationships.descendant_filter.include_adoptive = True
    model.relationships.descendant_filter.include_foster = True
    result, elapsed_ms = _timed(data, model)
    record_property("trees_ms", round(elapsed_ms, 1))
    print(f"\nancestor+descendant trees: {elapsed_ms:.1f} ms, {len(result)} matches "
          f"(descendants of root: {len(_closure(descendant_root, children))})")
    assert result
    assert elapsed_ms < LIMIT_MS


def test_dna_match_filter_is_fast(data, record_property) -> None:
    profile_by_id = {p.id: p for p in data.dna_profiles}
    busiest = defaultdict(int)
    for m in data.dna_matches:
        busiest[profile_by_id[m.profile1_id].person_id] += 1
    person_id = max(busiest, key=busiest.get)
    model = FilterModel()
    model.dna_clusters.dna_match_person_id = person_id
    result, elapsed_ms = _timed(data, model)
    record_property("dna_match_ms", round(elapsed_ms, 1))
    print(f"\nDNA match filter ({len(data.dna_profiles)} profiles, "
          f"{len(data.dna_matches)} matches): {elapsed_ms:.1f} ms, {len(result)} matches")
    assert result
    assert elapsed_ms < LIMIT_MS


def test_evaluate_twice_gives_the_same_result(data, roots) -> None:
    model = _full_model(roots)
    assert FilterEvaluator.evaluate(data, model) == FilterEvaluator.evaluate(data, model)


def test_evaluate_does_not_change_the_project(data, roots) -> None:
    before = _fingerprint(data)
    FilterEvaluator.evaluate(data, _full_model(roots))
    assert _fingerprint(data) == before


def test_evaluate_sees_an_in_memory_edit_and_stays_fast(roots, record_property) -> None:
    project = generate_project(persons=PERSONS, candidates=10)
    model = FilterModel()
    model.events_places.conditions = [
        EventCondition(condition_type=CONDITION_HAS, event_type="birth",
                       date_from="1999", date_to="1999", source_option="missing"),
    ]
    first, _ = _timed(project, model)
    new_person = Person(id="perf_new", sex="U", names=[Name(type="birth", given="Ny", surname="Test")])
    project.persons.append(new_person)
    project.events.append(Event(
        id="perf_new_birth", type="birth",
        participants=[Participant(person_id="perf_new", role="principal")],
        date=DateValue(value="1999-05-05", precision="day"),
    ))
    second, elapsed_ms = _timed(project, model)
    record_property("evaluate_after_edit_ms", round(elapsed_ms, 1))
    print(f"\nevaluate after edit: {elapsed_ms:.1f} ms")
    assert second == first | {"perf_new"}
    assert elapsed_ms < LIMIT_MS

