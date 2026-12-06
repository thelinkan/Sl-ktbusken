"""Tests for the Source_Filter (extend-filter, task 21.1, Requirement 26)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.event import Event, Participant, PlaceRef, SourceRef
from slaktbusken.model.filtering import evaluator as evaluator_module
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.events_eval import filter_events_places
from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import (
    TAB_EVENTS_PLACES,
    EventsPlacesSettings,
    FilterModel,
    make_condition,
)
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData
from slaktbusken.model.residence import Observation, ResidenceFact
from slaktbusken.model.source import Source
from slaktbusken.services.source_stats import compute_usage_stats

PERSONS = [f"p{i}" for i in range(6)]
SOURCES = ["s0", "s1", "s2"]


def _ref(source_id: str) -> SourceRef:
    return SourceRef(source_id=source_id, quality="primary")


def _project(events: list[Event], residences: list[ResidenceFact] | None = None) -> ProjectData:
    data = ProjectData()
    data.persons = [
        Person(id=p, sex="unknown", names=[Name(type="birth", given=p, surname="S")])
        for p in PERSONS
    ]
    data.sources = [Source(id=s, provider="p", source_type="t", title=s) for s in SOURCES]
    data.events = events
    data.residences = residences or []
    return data


def _event(eid: str, persons: list[str], sources: list[str], place: str | None = None) -> Event:
    return Event(
        id=eid,
        type="birth",
        participants=[Participant(person_id=p, role="principal") for p in persons],
        source_refs=[_ref(s) for s in sources],
        place=PlaceRef(place_id=place) if place else None,
    )


def _residence(rid: str, person: str, sources: list[str]) -> ResidenceFact:
    return ResidenceFact(
        id=rid,
        person_id=person,
        place_id="pl0",
        observations=[Observation(source_ref=_ref(s)) for s in sources],
    )


@st.composite
def _projects(draw) -> ProjectData:
    events = [
        _event(
            f"e{i}",
            draw(st.lists(st.sampled_from(PERSONS), max_size=3, unique=True)),
            draw(st.lists(st.sampled_from(SOURCES), max_size=2, unique=True)),
        )
        for i in range(draw(st.integers(0, 6)))
    ]
    residences = [
        _residence(
            f"r{i}",
            draw(st.sampled_from(PERSONS)),
            draw(st.lists(st.sampled_from(SOURCES), max_size=2, unique=True)),
        )
        for i in range(draw(st.integers(0, 4)))
    ]
    return _project(events, residences)


# Feature: extend-filter, Property 27: Source_Filter equals the usage statistics person ids
# **Validates: Requirements 26.3, 26.4**
@settings(max_examples=100, deadline=None)
@given(data=_projects(), source_id=st.sampled_from([*SOURCES, "missing_source"]))
def test_property_27_source_filter_equals_usage_stats_person_ids(data, source_id) -> None:
    model = FilterModel()
    model.events_places.source_id = source_id

    result = FilterEvaluator.evaluate(data, model)

    if source_id in SOURCES:
        expected = set(
            compute_usage_stats(source_id, data.events, data.residences).person_ids
        ) & {p.id for p in data.persons}
    else:
        expected = set()
    assert result == expected
    assert (
        EvaluationContext(data).source_person_ids(source_id)
        == (set(compute_usage_stats(source_id, data.events, data.residences).person_ids)
            if source_id in SOURCES else set())
    )


def test_neutral_state_and_active_condition() -> None:
    model = FilterModel()
    assert model.events_places.source_id is None
    assert model.total_count() == 0

    model.events_places.source_id = "s1"
    conditions = model.active_conditions()
    assert [c.key for c in conditions] == ["events_places.source"]
    assert conditions[0].tab == TAB_EVENTS_PLACES
    assert conditions[0].description == "Källa: s1"
    assert conditions[0].tooltip == ""
    assert model.tab_count(TAB_EVENTS_PLACES) == 1
    assert model.total_count() == 1


def test_make_condition_tooltip_defaults_empty() -> None:
    assert make_condition("k", "general", "d", lambda: None).tooltip == ""


def test_reset_touches_only_source_id() -> None:
    model = FilterModel()
    model.events_places.source_id = "s1"
    model.events_places.place_id = "pl0"
    model.general.given = "Anna"
    condition = next(
        c for c in model.active_conditions() if c.key == "events_places.source"
    )

    condition.reset()

    assert model.events_places.source_id is None
    assert model.events_places.place_id == "pl0"
    assert model.general.given == "Anna"

    model.events_places.source_id = "s1"
    model.events_places.reset()
    assert model.events_places.source_id is None


def test_source_filter_includes_event_and_residence_persons() -> None:
    data = _project(
        [_event("e1", ["p0", "p1"], ["s0"]), _event("e2", ["p2"], ["s1"])],
        [_residence("r1", "p3", ["s0"])],
    )
    model = FilterModel()
    model.events_places.source_id = "s0"
    assert FilterEvaluator.evaluate(data, model) == {"p0", "p1", "p3"}


def test_unknown_source_gives_empty_and_stays_active() -> None:
    data = _project([_event("e1", ["p0"], ["s0"])])
    model = FilterModel()
    model.events_places.source_id = "nope"
    assert FilterEvaluator.evaluate(data, model) == set()
    assert model.total_count() == 1
    assert EvaluationContext(data).source_person_ids("nope") == set()


def test_source_filter_combined_with_place_filter_is_and() -> None:
    data = _project(
        [
            _event("e1", ["p0"], ["s0"], place="pl0"),
            _event("e2", ["p1"], ["s0"], place="pl1"),
            _event("e3", ["p2"], ["s1"], place="pl0"),
        ]
    )
    data.places = [Place(id="pl0", type="ort", name="A"), Place(id="pl1", type="ort", name="B")]
    ctx = EvaluationContext(data)
    settings_ = EventsPlacesSettings(place_id="pl0", source_id="s0")
    assert filter_events_places(ctx, settings_, set(PERSONS)) == {"p0"}


def test_usage_stats_called_once_per_evaluation(monkeypatch) -> None:
    data = _project([_event("e1", ["p0"], ["s0"])])
    calls: list[str] = []
    original = evaluator_module.compute_usage_stats

    def counting(source_id, events, residences=None):
        calls.append(source_id)
        return original(source_id, events, residences)

    monkeypatch.setattr(evaluator_module, "compute_usage_stats", counting)
    model = FilterModel()
    model.events_places.source_id = "s0"

    FilterEvaluator.evaluate(data, model)
    assert calls == ["s0"]

    ctx = EvaluationContext(data)
    ctx.source_person_ids("s0")
    ctx.source_person_ids("s0")
    assert calls == ["s0", "s0"]
