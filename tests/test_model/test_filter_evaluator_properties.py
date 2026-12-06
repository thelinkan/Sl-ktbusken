"""Property tests for evaluator-wide guarantees (extend-filter, task 4.15).

Properties 22, 24, 25 and 26 of the design.
"""

from __future__ import annotations

import copy

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.dna import DnaCluster, DnaMatch, DnaProfile
from slaktbusken.model.event import DateValue, Event, Participant, PlaceRef, SourceRef
from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.filtering.dna_eval import filter_dna_clusters
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.event_condition import EventCondition
from slaktbusken.model.filtering.events_eval import filter_events_places
from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import (
    TAB_DNA_CLUSTERS,
    TAB_EVENTS_PLACES,
    TAB_GENERAL,
    TAB_RELATIONSHIPS,
    TAB_RESEARCH,
    FilterModel,
    GeneralSettings,
)
from slaktbusken.model.filtering.general_eval import filter_general
from slaktbusken.model.filtering.relationships_eval import filter_relationships
from slaktbusken.model.filtering.research_eval import filter_research
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData
from slaktbusken.model.source import Source
from slaktbusken.ui.person_list_panel import build_person_display_list
from tests.test_model.filter_strategies import filter_models
from tests.test_model.legacy_filter_oracle import FilterCriteria, filter_persons

PERSONS = [f"p{i}" for i in range(6)]
PLACES = [f"pl{i}" for i in range(5)]
DANGLING_PERSONS = ["ghost1", "ghost2"]
DANGLING_PLACES = ["nowhere1", "nowhere2"]
SOURCES = ["src0", "src1"]
DANGLING_SOURCES = ["nosrc1"]

_person_ref = st.sampled_from([*PERSONS, *DANGLING_PERSONS])
_place_ref = st.sampled_from([*PLACES, *DANGLING_PLACES])

# ---------------------------------------------------------------------------
# Property 22
# ---------------------------------------------------------------------------

_NAME_ALPHABET = "abcABCåÄö *"
_name_text = st.text(alphabet=_NAME_ALPHABET, max_size=6)
_needle_alphabet = "abcABCåÄö "


@st.composite
def _name_persons(draw):
    count = draw(st.integers(1, 5))
    persons = []
    for i in range(count):
        names = [
            Name(type=draw(st.sampled_from(["birth", "married", "other"])),
                 given=draw(_name_text), surname=draw(_name_text))
            for _ in range(draw(st.integers(1, 3)))
        ]
        persons.append(
            Person(
                id=f"p{i}",
                sex="unknown",
                names=names,
                title=draw(st.one_of(st.none(), _name_text)),
                occupation=draw(st.one_of(st.none(), _name_text)),
            )
        )
    return persons


def _needle(draw, values: list[str]) -> str:
    """Either free text or a case-changed slice of an existing value."""
    free = draw(st.text(alphabet=_needle_alphabet, max_size=3))
    values = [v.replace("*", "") for v in values if v.replace("*", "")]
    if not values:
        return free
    value = draw(st.sampled_from(values))
    start = draw(st.integers(0, len(value) - 1))
    end = draw(st.integers(start + 1, len(value)))
    piece = value[start:end]
    piece = draw(st.sampled_from([piece, piece.upper(), piece.lower(), f"  {piece} "]))
    return draw(st.sampled_from([free, piece]))


@st.composite
def _p22_input(draw):
    persons = draw(_name_persons())
    given = _needle(draw, [n.given for p in persons for n in p.names])
    surname = _needle(draw, [n.surname for p in persons for n in p.names])
    title = _needle(draw, [p.title or "" for p in persons])
    occupation = _needle(draw, [p.occupation or "" for p in persons])
    return persons, given, surname, title, occupation


@settings(max_examples=150, deadline=None)
@given(case=_p22_input())
def test_property_22_general_fields_agree_with_previous_filter(case) -> None:
    """Feature: extend-filter, Property 22: Preserved General-tab fields agree with the previous filter

    **Validates: Requirements 9.11, 17.15, 21.1, 21.2, 22.6, 23.1, 23.2, 23.8**
    """
    persons, given, surname, title, occupation = case
    data = ProjectData()
    data.persons = persons

    infos = build_person_display_list(persons, [], [])
    names = {p.id: p.names for p in persons}
    old = {
        i.person_id
        for i in filter_persons(
            infos,
            FilterCriteria(title=title, given=given, surname=surname, occupation=occupation),
            all_persons_names=names,
        )
    }
    model = FilterModel(
        general=GeneralSettings(
            given=given, surname=surname, title=title, occupation=occupation
        )
    )
    assert FilterEvaluator.evaluate(data, model) == old


# ---------------------------------------------------------------------------
# Project strategy shared by properties 24-26
# ---------------------------------------------------------------------------


@st.composite
def _projects(draw) -> ProjectData:
    data = ProjectData()
    for pid in PERSONS:
        data.persons.append(
            Person(
                id=pid,
                sex=draw(st.sampled_from(["M", "F", "X", "U", "unknown"])),
                names=[
                    Name(
                        type=draw(st.sampled_from(["birth", "married"])),
                        given=draw(st.sampled_from(["Anna", "Per*", "Olof", "", "Eva"])),
                        surname=draw(st.sampled_from(["Berg", "Lind", "", "Ek"])),
                    )
                ],
                title=draw(st.sampled_from([None, "Bonde", "Dr"])),
                occupation=draw(st.sampled_from([None, "Smed", "Bonde"])),
                notes=draw(st.sampled_from(["", "abc", "Bonde"])),
            )
        )
    data.sources = [
        Source(id=sid, provider="p", source_type="t", title=sid) for sid in SOURCES
    ]
    for pid in PLACES:
        data.places.append(
            Place(
                id=pid,
                type="ort",
                name=pid,
                parent_place_id=draw(st.sampled_from([None, *PLACES, "missing_parent"])),
            )
        )
    families: list[Family] = []
    for i in range(draw(st.integers(0, 4))):
        partners = draw(st.lists(_person_ref, max_size=2, unique=True))
        links = [
            ParentChildLink(
                child_id=draw(_person_ref),
                parent_id=draw(st.sampled_from([None, *PERSONS, "ghost1"])),
                parentage_type=draw(
                    st.sampled_from(["biological", "adoptive", "foster", "step"])
                ),
            )
            for _ in range(draw(st.integers(0, 3)))
        ]
        families.append(
            Family(
                id=f"f{i}",
                partners=[FamilyPartner(p, "partner") for p in partners],
                children=sorted({link.child_id for link in links}),
                parent_child_links=links,
            )
        )
    data.families = families
    for i in range(draw(st.integers(0, 6))):
        year = draw(st.sampled_from([None, 1800, 1850, 1900]))
        place = draw(st.sampled_from([None, *PLACES, *DANGLING_PLACES]))
        event = Event(
            id=f"e{i}",
            type=draw(st.sampled_from(["birth", "death", "marriage", "baptism"])),
            participants=[
                Participant(person_id=p, role="principal")
                for p in draw(st.lists(_person_ref, max_size=2))
            ],
            date=None if year is None else DateValue(value=f"{year}-05-05", precision="day"),
            place=None if place is None else PlaceRef(place_id=place),
            cause_of_death=draw(st.sampled_from([None, "cancer"])),
            source_refs=[
                SourceRef(source_id=s, quality="primary")
                for s in draw(st.lists(st.sampled_from(SOURCES), max_size=2, unique=True))
            ],
        )
        data.events.append(event)
        if families and draw(st.booleans()):
            draw(st.sampled_from(families)).event_ids.append(event.id)
    profiles = [
        DnaProfile(id=f"d{i}", person_id=draw(_person_ref), company_id="c", test_type="autosomal")
        for i in range(draw(st.integers(0, 4)))
    ]
    data.dna_profiles = profiles
    if profiles:
        ids = [p.id for p in profiles]
        data.dna_matches = [
            DnaMatch(id=f"m{i}", profile1_id=draw(st.sampled_from(ids)),
                     profile2_id=draw(st.sampled_from([*ids, "d_missing"])))
            for i in range(draw(st.integers(0, 4)))
        ]
    data.dna_clusters = [
        DnaCluster(
            id=f"k{i}",
            name=draw(st.sampled_from(["Alpha", "beta", ""])),
            person_ids=draw(st.lists(_person_ref, max_size=3)),
        )
        for i in range(draw(st.integers(0, 2)))
    ]
    return data


@st.composite
def _models(draw) -> FilterModel:
    """A generated model whose person and place ids refer to the project pool."""
    model = draw(filter_models())
    model.events_places.conditions = model.events_places.conditions[:4]
    if model.events_places.place_id is not None:
        model.events_places.place_id = draw(_place_ref)
    for condition in model.events_places.conditions:
        if condition.place_id is not None:
            condition.place_id = draw(_place_ref)
        # Keep year-shaped dates so the date conditions can actually match.
        condition.date_from = draw(st.sampled_from([None, "1800", "1850", "1900", "x"]))
        condition.date_to = draw(st.sampled_from([None, "1850", "1900", "2000"]))
    for relation in (
        model.relationships.ancestor_filter,
        model.relationships.descendant_filter,
    ):
        if relation.person_id is not None:
            relation.person_id = draw(_person_ref)
    if model.dna_clusters.dna_match_person_id is not None:
        model.dna_clusters.dna_match_person_id = draw(_person_ref)
    if model.events_places.source_id is not None:
        model.events_places.source_id = draw(st.sampled_from([*SOURCES, *DANGLING_SOURCES]))
    if model.general.title.strip():
        model.general.title = draw(st.sampled_from(["bond", "DR", model.general.title]))
    return model


def _naive_evaluate(data: ProjectData, model: FilterModel) -> set[str]:
    """Evaluate each person alone with a brand-new EvaluationContext per step."""
    result: set[str] = set()
    steps = (
        (TAB_GENERAL, filter_general, lambda m: m.general),
        (TAB_EVENTS_PLACES, filter_events_places, lambda m: m.events_places),
        (TAB_RELATIONSHIPS, filter_relationships, lambda m: m.relationships),
        (TAB_DNA_CLUSTERS, filter_dna_clusters, lambda m: m.dna_clusters),
        (TAB_RESEARCH, filter_research, lambda m: m.research),
    )
    for person in data.persons:
        remaining = {person.id}
        for tab, func, get in steps:
            if not remaining:
                break
            if model.tab_count(tab) == 0:
                continue
            remaining &= func(EvaluationContext(data), get(model), remaining)
        result |= remaining
    return result


def _mutate(data: ProjectData, choice: int) -> None:
    """Simulate an unsaved in-memory edit."""
    if choice == 0 and data.persons:
        data.persons.pop(0)
    elif choice == 1:
        data.persons.append(
            Person(id="p_new", sex="M", names=[Name(type="birth", given="Anna", surname="Berg")],
                   title="Bonde")
        )
    elif choice == 2 and data.events:
        data.events.pop()
    elif choice == 3:
        data.events.append(
            Event(id="e_new", type="birth",
                  participants=[Participant(person_id=PERSONS[0], role="principal")],
                  place=PlaceRef(place_id=PLACES[0]))
        )
    elif choice == 4 and data.persons:
        data.persons[0].title = "Bonde"
        data.persons[0].names[0].surname = "Lind"
    elif choice == 5:
        data.dna_profiles.append(
            DnaProfile(id="d_new", person_id=PERSONS[1], company_id="c", test_type="autosomal")
        )


# ---------------------------------------------------------------------------
# Property 24
# ---------------------------------------------------------------------------


@settings(max_examples=150, deadline=None)
@given(data=_projects(), model=_models(), choice=st.integers(0, 5))
def test_property_24_memoised_matches_naive_including_unsaved_data(data, model, choice) -> None:
    """Feature: extend-filter, Property 24: Memoised evaluation matches a naive, non-memoised evaluation, including on unsaved data

    **Validates: Requirements 9.11, 17.15, 21.1, 21.2, 22.6, 23.1, 23.2, 23.8**
    """
    assert FilterEvaluator.evaluate(data, model) == _naive_evaluate(data, model)

    _mutate(data, choice)  # unsaved edit in memory
    after = FilterEvaluator.evaluate(data, model)
    assert after == _naive_evaluate(data, model)
    assert after <= {p.id for p in data.persons}


# ---------------------------------------------------------------------------
# Property 25
# ---------------------------------------------------------------------------


@settings(max_examples=150, deadline=None)
@given(data=_projects(), model=_models())
def test_property_25_evaluation_never_mutates_project_data(data, model) -> None:
    """Feature: extend-filter, Property 25: Evaluation never mutates Project_Data

    **Validates: Requirements 9.11, 17.15, 21.1, 21.2, 22.6, 23.1, 23.2, 23.8**
    """
    snapshot = copy.deepcopy(data)
    text_before = repr(data)
    model_before = copy.deepcopy(model)

    FilterEvaluator.evaluate(data, model)

    assert data == snapshot
    assert repr(data) == text_before
    assert model == model_before  # the model is read only as well


# ---------------------------------------------------------------------------
# Property 26
# ---------------------------------------------------------------------------


@st.composite
def _dangling_models(draw) -> FilterModel:
    model = draw(filter_models())
    model.events_places.place_id = draw(st.sampled_from(DANGLING_PLACES))
    model.events_places.source_id = draw(st.sampled_from(DANGLING_SOURCES))
    model.relationships.ancestor_filter.person_id = draw(st.sampled_from(DANGLING_PERSONS))
    model.relationships.descendant_filter.person_id = draw(st.sampled_from(DANGLING_PERSONS))
    model.dna_clusters.dna_match_person_id = draw(st.sampled_from(DANGLING_PERSONS))
    model.events_places.conditions = [
        EventCondition(
            condition_type=draw(st.sampled_from(["has", "missing", "multiple"])),
            event_type=draw(st.sampled_from(["all", "birth", "death"])),
            place_option="specific",
            place_id=draw(st.sampled_from(DANGLING_PLACES)),
        )
        for _ in range(draw(st.integers(0, 3)))
    ]
    return model


@settings(max_examples=150, deadline=None)
@given(data=_projects(), model=_dangling_models())
def test_property_26_dangling_references_evaluate_without_error(data, model) -> None:
    """Feature: extend-filter, Property 26: A dangling person or place reference evaluates without error

    **Validates: Requirements 9.11, 17.15, 21.1, 21.2, 22.6, 23.1, 23.2, 23.8**
    """
    active_before = [c.key for c in model.active_conditions()]
    result = FilterEvaluator.evaluate(data, model)

    assert isinstance(result, set)
    assert result <= {p.id for p in data.persons}
    # The dangling id still counts as an active condition.
    assert [c.key for c in model.active_conditions()] == active_before
    assert model.tab_count(TAB_EVENTS_PLACES) >= 1 + len(model.events_places.conditions)
    assert model.tab_count(TAB_RELATIONSHIPS) >= 2
    assert model.tab_count(TAB_DNA_CLUSTERS) >= 1
    # A dangling Ancestor_Filter person leaves nothing.
    assert result == set()
