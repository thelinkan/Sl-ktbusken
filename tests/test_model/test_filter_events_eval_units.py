"""Unit tests for Event_Conditions and the Place_Filter (extend-filter, task 4.7)."""

from __future__ import annotations

from slaktbusken.model.event import DateValue, Event, Participant, PlaceRef, SourceRef
from slaktbusken.model.family import Family, FamilyPartner
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.event_condition import (
    CONDITION_HAS,
    CONDITION_MISSING,
    CONDITION_MULTIPLE,
    EVENT_TYPE_ALL,
    EventCondition,
)
from slaktbusken.model.filtering.events_eval import filter_events_places
from slaktbusken.model.filtering.filter_model import EventsPlacesSettings
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData

SRC = [SourceRef(source_id="s1", quality="primary")]


def _date(value: str) -> DateValue:
    precision = {4: "year", 7: "month", 10: "day"}[len(value)]
    return DateValue(value=value, precision=precision)


def _ev(
    eid: str,
    type_: str,
    pid: str = "p",
    date: str | None = None,
    place: str | None = None,
    sources: bool = False,
    cause: str | None = None,
) -> Event:
    return Event(
        id=eid,
        type=type_,
        participants=[Participant(person_id=pid, role="principal")],
        date=_date(date) if date else None,
        place=PlaceRef(place_id=place) if place else None,
        source_refs=list(SRC) if sources else [],
        cause_of_death=cause,
    )


def _data(events: list[Event], places: list[Place] | None = None,
          families: list[Family] | None = None, persons=("p",)) -> ProjectData:
    data = ProjectData()
    data.persons = [
        Person(id=p, sex="unknown", names=[Name(type="birth", given=p, surname="S")])
        for p in persons
    ]
    data.events = events
    data.places = places or []
    data.families = families or []
    return data


def _run(data: ProjectData, *conditions: EventCondition, place_id: str | None = None,
         candidates: set[str] | None = None) -> set[str]:
    ctx = EvaluationContext(data)
    settings = EventsPlacesSettings(place_id=place_id, conditions=list(conditions))
    return filter_events_places(ctx, settings, candidates or {p.id for p in data.persons})


def _has(type_: str = EVENT_TYPE_ALL, **kw) -> EventCondition:
    return EventCondition(condition_type=CONDITION_HAS, event_type=type_, **kw)


def _missing(type_: str = EVENT_TYPE_ALL) -> EventCondition:
    return EventCondition(condition_type=CONDITION_MISSING, event_type=type_)


def _multiple(type_: str = EVENT_TYPE_ALL) -> EventCondition:
    return EventCondition(condition_type=CONDITION_MULTIPLE, event_type=type_)


def _place(pid: str, parent: str | None = None, name: str = "X", type_: str = "ort") -> Place:
    return Place(id=pid, type=type_, name=name, parent_place_id=parent)


# ---------------------------------------------------------------------------
# Has, Missing, Multiple
# ---------------------------------------------------------------------------


def test_neutral_settings_return_candidates() -> None:
    data = _data([])
    assert _run(data) == {"p"}


def test_has_missing_and_multiple_by_type() -> None:
    data = _data([_ev("e1", "birth"), _ev("e2", "burial"), _ev("e3", "burial")])
    assert _run(data, _has("birth")) == {"p"}
    assert _run(data, _has("death")) == set()
    assert _run(data, _missing("death")) == {"p"}
    assert _run(data, _missing("birth")) == set()
    assert _run(data, _multiple("burial")) == {"p"}
    assert _run(data, _multiple("birth")) == set()


def test_multiple_sources_on_one_event_count_once() -> None:
    event = _ev("e1", "birth", date="1800", sources=True)
    event.source_refs.append(SourceRef(source_id="s2", quality="primary"))
    event.date.source_refs.append(SourceRef(source_id="s3", quality="primary"))
    assert _run(_data([event]), _multiple("birth")) == set()


def test_all_types_variants() -> None:
    none = _data([])
    one = _data([_ev("e1", "birth")])
    two_types = _data([_ev("e1", "birth"), _ev("e2", "death")])
    same_type = _data([_ev("e1", "birth"), _ev("e2", "birth")])
    assert _run(none, _has()) == set()
    assert _run(one, _has()) == {"p"}
    assert _run(none, _missing()) == {"p"}
    assert _run(one, _missing()) == set()
    assert _run(one, _multiple()) == set()
    assert _run(two_types, _multiple()) == set()
    assert _run(same_type, _multiple()) == {"p"}


def test_event_reached_by_participant_and_family_counts_once() -> None:
    event = _ev("m1", "marriage")
    family = Family(
        id="f", partners=[FamilyPartner(person_id="p", role="partner")], children=[],
        event_ids=["m1"],
    )
    assert _run(_data([event], families=[family]), _multiple("marriage")) == set()


def test_family_events_counted_via_event_ids() -> None:
    event = Event(id="m1", type="marriage", participants=[])
    family = Family(
        id="f",
        partners=[FamilyPartner("p", "partner"), FamilyPartner("q", "partner")],
        children=[],
        event_ids=["m1"],
    )
    data = _data([event], families=[family], persons=("p", "q", "r"))
    assert _run(data, _has("marriage")) == {"p", "q"}
    assert _run(data, _missing("marriage")) == {"r"}


# ---------------------------------------------------------------------------
# Multiple conditions, same-event matching, hidden fields
# ---------------------------------------------------------------------------


def test_several_conditions_may_be_satisfied_by_different_events() -> None:
    data = _data([_ev("e1", "birth", date="1800"), _ev("e2", "death", date="1870")])
    assert _run(data, _has("birth", date_to="1850"), _has("death", date_from="1860")) == {"p"}
    assert _run(data, _has("birth", date_to="1850"), _has("death", date_to="1860")) == set()


def test_same_event_must_satisfy_all_requirements() -> None:
    data = _data([
        _ev("e1", "birth", date="1800", place="a", sources=False),
        _ev("e2", "birth", date="1900", place="b", sources=True),
    ])
    # date 1800 and source present are on different events
    assert _run(data, _has("birth", date_to="1850", source_option="has")) == set()
    assert _run(data, _has("birth", date_to="1850", source_option="missing")) == {"p"}
    # place b with date <= 1850 are on different events
    assert _run(data, _has("birth", date_to="1850", place_option="specific", place_id="b")) == set()


def test_cause_of_death_same_event() -> None:
    data = _data([_ev("d1", "death", cause="cancer"), _ev("d2", "death")])
    assert _run(data, _has("death", cause_of_death_option="missing")) == {"p"}
    assert _run(data, _has("death", cause_of_death_option="has")) == {"p"}
    data2 = _data([_ev("d1", "death", date="1900", cause="cancer"), _ev("d2", "death", date="1950")])
    assert _run(data2, _has("death", date_from="1940", cause_of_death_option="has")) == set()


def test_hidden_fields_ignored_for_missing_and_multiple() -> None:
    data = _data([_ev("e1", "birth"), _ev("e2", "birth")])
    hidden = dict(
        date_from="2000", date_to="2010", place_option="specific", place_id="nowhere",
        source_option="has", cause_of_death_option="has",
    )
    assert _run(data, EventCondition(condition_type=CONDITION_MULTIPLE, event_type="birth", **hidden)) == {"p"}
    assert _run(data, EventCondition(condition_type=CONDITION_MISSING, event_type="death", **hidden)) == {"p"}


def test_cause_of_death_ignored_for_non_death_and_all_types() -> None:
    data = _data([_ev("e1", "birth"), _ev("e2", "death")])
    assert _run(data, _has("birth", cause_of_death_option="has")) == {"p"}
    assert _run(data, _has(EVENT_TYPE_ALL, cause_of_death_option="has")) == {"p"}
    assert _run(data, _has(EVENT_TYPE_ALL, cause_of_death_option="specific",
                           cause_of_death_text="zzz")) == {"p"}


def test_person_without_death_event_excluded_from_all_cause_options() -> None:
    data = _data([_ev("e1", "birth")])
    for option in ("all", "has", "missing"):
        assert _run(data, _has("death", cause_of_death_option=option)) == set()
    assert _run(
        data, _has("death", cause_of_death_option="specific", cause_of_death_text="x")
    ) == set()


# ---------------------------------------------------------------------------
# Marriage example, Requirement 11.12
# ---------------------------------------------------------------------------


def _marriages() -> ProjectData:
    return _data(
        [
            _ev("m1", "marriage", date="1825", place="uppsala", sources=False),
            _ev("m2", "marriage", date="1835", place="stockholm", sources=True),
            _ev("m3", "marriage", date="1845", place="uppsala", sources=True),
        ],
        places=[_place("uppsala", name="Uppsala"), _place("stockholm", name="Stockholm")],
    )


def test_marriage_example_all_seven_results() -> None:
    data = _marriages()

    def run(**kw) -> set[str]:
        return _run(data, _has("marriage", **kw))

    uppsala = dict(place_option="specific", place_id="uppsala")
    assert run(date_from="1830", date_to="1840") == {"p"}
    assert run(**uppsala) == {"p"}
    assert run(source_option="missing") == {"p"}
    assert run(date_from="1830", date_to="1840", **uppsala) == set()
    assert run(date_from="1830", date_to="1840", source_option="missing") == set()
    assert run(date_from="1820", date_to="1830", source_option="missing", **uppsala) == {"p"}
    assert run(date_from="1840", date_to="1850", source_option="has", **uppsala) == {"p"}


# ---------------------------------------------------------------------------
# Requirement 11.13 searches and combinations (25.6)
# ---------------------------------------------------------------------------


def test_born_before_year_without_death_event() -> None:
    data = _data(
        [_ev("a1", "birth", "a", "1800"), _ev("b1", "birth", "b", "1800"),
         _ev("b2", "death", "b", "1850"), _ev("c1", "birth", "c", "1900")],
        persons=("a", "b", "c"),
    )
    assert _run(data, _has("birth", date_to="1849"), _missing("death")) == {"a"}


def test_death_event_without_cause() -> None:
    data = _data(
        [_ev("a1", "death", "a"), _ev("b1", "death", "b", cause="x"), _ev("c1", "birth", "c")],
        persons=("a", "b", "c"),
    )
    assert _run(data, _has("death", cause_of_death_option="missing")) == {"a"}


def test_at_least_one_event_without_source_or_place() -> None:
    data = _data(
        [_ev("a1", "birth", "a", sources=True, place="x"), _ev("a2", "death", "a", sources=True, place="x"),
         _ev("b1", "birth", "b", sources=True, place="x"), _ev("b2", "death", "b", place=None)],
        places=[_place("x")], persons=("a", "b"),
    )
    assert _run(data, _has(source_option="missing")) == {"b"}
    assert _run(data, _has(place_option="missing")) == {"b"}


def test_born_within_county_in_period() -> None:
    places = [_place("lan", name="Uppsala län", type_="lan"),
              _place("socken", "lan", "Hammar"), _place("other", None, "Annat")]
    data = _data(
        [_ev("a1", "birth", "a", "1820", "socken"), _ev("b1", "birth", "b", "1820", "other"),
         _ev("c1", "birth", "c", "1900", "socken")],
        places=places, persons=("a", "b", "c"),
    )
    cond = _has("birth", date_from="1800", date_to="1850", place_option="specific", place_id="lan")
    assert _run(data, cond) == {"a"}


def test_multiple_birth_events() -> None:
    data = _data(
        [_ev("a1", "birth", "a"), _ev("a2", "birth", "a"), _ev("b1", "birth", "b")],
        persons=("a", "b"),
    )
    assert _run(data, _multiple("birth")) == {"a"}


def test_burial_but_no_death_event() -> None:
    data = _data(
        [_ev("a1", "burial", "a"), _ev("b1", "burial", "b"), _ev("b2", "death", "b")],
        persons=("a", "b"),
    )
    assert _run(data, _has("burial"), _missing("death")) == {"a"}


def test_marriage_in_period_lacking_source() -> None:
    data = _marriages()
    assert _run(data, _has("marriage", date_from="1820", date_to="1830", source_option="missing")) == {"p"}
    assert _run(data, _has("marriage", date_from="1830", date_to="1850", source_option="missing")) == set()


def test_combination_born_in_period_with_unsourced_birth() -> None:
    data = _data(
        [_ev("a1", "birth", "a", "1820", sources=False), _ev("b1", "birth", "b", "1820", sources=True),
         _ev("c1", "birth", "c", "1900", sources=False)],
        persons=("a", "b", "c"),
    )
    cond = _has("birth", date_from="1800", date_to="1850", source_option="missing")
    assert _run(data, cond) == {"a"}


def test_combination_marriage_in_period_and_place_lacking_source() -> None:
    data = _marriages()
    cond = _has("marriage", date_from="1820", date_to="1830", place_option="specific",
                place_id="uppsala", source_option="missing")
    assert _run(data, cond) == {"p"}
    cond2 = _has("marriage", date_from="1840", date_to="1850", place_option="specific",
                 place_id="uppsala", source_option="missing")
    assert _run(data, cond2) == set()


# ---------------------------------------------------------------------------
# Place_Filter
# ---------------------------------------------------------------------------


def test_migrated_socken_place_found_by_place_filter() -> None:
    places = [_place("s1", None, "Hammar", "socken")]
    data = _data([_ev("e1", "birth", "a", place="s1"), _ev("e2", "birth", "b")],
                 places=places, persons=("a", "b"))
    assert _run(data, place_id="s1") == {"a"}


def test_identical_place_names_with_different_ids() -> None:
    places = [_place("p1", None, "Hammar"), _place("p2", None, "Hammar")]
    data = _data([_ev("e1", "birth", "a", place="p1"), _ev("e2", "birth", "b", place="p2")],
                 places=places, persons=("a", "b"))
    assert _run(data, place_id="p1") == {"a"}
    assert _run(data, place_id="p2") == {"b"}


def test_place_filter_includes_descendants() -> None:
    places = [_place("land"), _place("lan", "land"), _place("by", "lan"), _place("x")]
    data = _data(
        [_ev("e1", "birth", "a", place="by"), _ev("e2", "birth", "b", place="x"),
         _ev("e3", "birth", "c", place="lan")],
        places=places, persons=("a", "b", "c"),
    )
    assert _run(data, place_id="land") == {"a", "c"}
    assert _run(data, place_id="by") == {"a"}


def test_place_filter_ignores_from_place_and_residences() -> None:
    event = Event(
        id="f1", type="flytt",
        participants=[Participant(person_id="p", role="principal")],
        from_place=PlaceRef(place_id="origin"),
    )
    data = _data([event], places=[_place("origin")])
    assert _run(data, place_id="origin") == set()


def test_place_filter_combined_with_condition_uses_and() -> None:
    places = [_place("x")]
    data = _data([_ev("e1", "birth", place="x")], places=places)
    assert _run(data, _has("death"), place_id="x") == set()
    assert _run(data, _has("birth"), place_id="x") == {"p"}
