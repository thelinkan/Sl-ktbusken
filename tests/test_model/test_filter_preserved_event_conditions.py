"""Old event-type checkboxes and year ranges reproduced as Event_Conditions.

Task 13.6 (Requirements 21.1-21.5, 25.5): every old ``event_types`` checkbox and
every old birth/death/marriage year range can be expressed as a single ``Has``
Event_Condition and gives the same persons as the frozen legacy oracle
(``legacy_filter_oracle.filter_persons`` over ``build_person_display_list``).

The equivalence holds on projects where each person has at most one event of the
relevant kind. The documented differences (several events, OR vs AND) are
pinned separately in ``TestKnownDifferences``.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from slaktbusken.model.event import DateValue, Event, Participant
from slaktbusken.model.family import Family, FamilyPartner
from slaktbusken.model.filtering.event_condition import EventCondition
from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import FilterModel
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData
from slaktbusken.ui.person_list_panel import build_person_display_list
from slaktbusken.ui.swedish_locale import (
    EVENT_TYPE_LABELS,
    FAMILY_EVENT_TYPE_LABELS,
    INDIVIDUAL_EVENT_TYPE_LABELS,
)
from tests.test_model.legacy_filter_oracle import FilterCriteria, filter_persons

# Types outside EVENT_TYPE_LABELS (custom event types are free text in the file).
UNLISTED_TYPES = ["my_custom_type"]


def _person(pid: str) -> Person:
    return Person(id=pid, sex="M", names=[Name(type="birth", given=pid, surname="X")])


def _date(value: str) -> DateValue:
    precision = {4: "year", 7: "month", 10: "day"}[len(value)]
    return DateValue(value=value, precision=precision)


def _oracle(data: ProjectData, **criteria) -> set[str]:
    display = build_person_display_list(
        data.persons, data.events, data.places, data.families,
        data.dna_clusters, data.dna_profiles, data.dna_companies,
    )
    names = {p.id: p.names for p in data.persons}
    result = filter_persons(display, FilterCriteria(**criteria), names, None)
    return {item.person_id for item in result}


def _new(data: ProjectData, *conditions: EventCondition) -> set[str]:
    model = FilterModel()
    model.events_places.conditions = list(conditions)
    return FilterEvaluator.evaluate(data, model)


def _has(event_type: str, date_from=None, date_to=None) -> EventCondition:
    return EventCondition(
        condition_type="has", event_type=event_type, date_from=date_from, date_to=date_to
    )


def _individual_event(pid: str, etype: str, date: str | None = None) -> Event:
    return Event(
        id=f"ev_{pid}_{etype}",
        type=etype,
        participants=[Participant(person_id=pid, role="principal")],
        date=_date(date) if date else None,
    )


def _family_event(pid: str, etype: str, date: str | None = None) -> tuple[Event, Family]:
    """A family event reachable only through the family's ``event_ids``."""
    event = Event(
        id=f"ev_{pid}_{etype}",
        type=etype,
        participants=[],
        date=_date(date) if date else None,
    )
    family = Family(
        id=f"fam_{pid}_{etype}",
        partners=[FamilyPartner(person_id=pid, role="husband")],
        children=[],
        event_ids=[event.id],
    )
    return event, family


# ---------------------------------------------------------------------------
# (1) Every event type checkbox == one Has condition
# ---------------------------------------------------------------------------


def _all_types_project() -> tuple[ProjectData, list[str]]:
    """One person per event type, each with exactly that one event, plus a person with none."""
    data = ProjectData()
    types = list(EVENT_TYPE_LABELS) + UNLISTED_TYPES
    for index, etype in enumerate(types):
        pid = f"p{index}"
        data.persons.append(_person(pid))
        if etype in FAMILY_EVENT_TYPE_LABELS:
            event, family = _family_event(pid, etype)
            data.events.append(event)
            data.families.append(family)
        else:
            data.events.append(_individual_event(pid, etype))
    data.persons.append(_person("nobody"))
    return data, types


class TestEventTypeCheckboxes:
    def test_type_list_covers_individual_family_flytt_and_custom(self) -> None:
        types = set(EVENT_TYPE_LABELS)
        assert set(INDIVIDUAL_EVENT_TYPE_LABELS) < types
        assert set(FAMILY_EVENT_TYPE_LABELS) < types
        assert {"flytt", "custom_individual_event", "custom_family_event"} <= types

    @pytest.mark.parametrize("etype", [*EVENT_TYPE_LABELS, *UNLISTED_TYPES])
    def test_single_has_condition_equals_old_checkbox(self, etype: str) -> None:
        data, types = _all_types_project()
        expected = {f"p{types.index(etype)}"}
        old = _oracle(data, event_types={etype})
        assert old == expected  # the oracle itself selects exactly that person
        assert _new(data, _has(etype)) == old

    def test_every_person_is_selected_by_exactly_its_own_type(self) -> None:
        data, types = _all_types_project()
        for index, etype in enumerate(types):
            assert _new(data, _has(etype)) == {f"p{index}"}


# ---------------------------------------------------------------------------
# (2) Year ranges
# ---------------------------------------------------------------------------

# (value, expected date text) pairs used for birth/death/marriage persons.
_DATES = ["1799", "1800", "1800-06-15", "1825", "1850", "1850-12-31", "1851", "1900-01"]

_RANGES = [
    ("1800", ""),  # from only
    ("1801", ""),
    ("", "1850"),  # to only
    ("", "1849"),
    ("1800", "1850"),  # both, inclusive boundaries on both ends
    ("1850", "1850"),
    ("1825", "1825"),
    ("1851", "1800"),  # empty range: old nothing matches
]


def _years_project(kind: str) -> ProjectData:
    """Persons with one ``kind`` event each (dated or not) and persons without one."""
    data = ProjectData()
    for index, date in enumerate([*_DATES, None]):
        pid = f"y{index}"
        data.persons.append(_person(pid))
        if kind == "marriage":
            event, family = _family_event(pid, "marriage", date)
            data.events.append(event)
            data.families.append(family)
        else:
            data.events.append(_individual_event(pid, kind, date))
    data.persons.append(_person("no_event"))
    # A person whose only event is of another type must not match either.
    data.persons.append(_person("other_only"))
    data.events.append(_individual_event("other_only", "baptism", "1820"))
    return data


@pytest.mark.parametrize("kind", ["birth", "death", "marriage"])
@pytest.mark.parametrize(("date_from", "date_to"), _RANGES)
def test_year_range_equals_has_condition_with_dates(kind, date_from, date_to) -> None:
    data = _years_project(kind)
    old = _oracle(
        data,
        **{f"{kind}_year_from": date_from, f"{kind}_year_to": date_to},
    )
    new = _new(data, _has(kind, date_from or None, date_to or None))
    assert new == old


@pytest.mark.parametrize("kind", ["birth", "death", "marriage"])
def test_year_range_literal_results(kind) -> None:
    """Literal pins: boundaries inclusive, undated and event-less persons never match."""
    data = _years_project(kind)
    both = _new(data, _has(kind, "1800", "1850"))
    # y1 1800, y2 1800-06-15, y3 1825, y4 1850, y5 1850-12-31
    assert both == {"y1", "y2", "y3", "y4", "y5"}
    assert "y0" not in both and "y6" not in both  # 1799 and 1851
    assert "y8" not in both  # no date
    assert "no_event" not in both and "other_only" not in both
    assert _new(data, _has(kind, date_from="1851")) == {"y6", "y7"}
    assert _new(data, _has(kind, date_to="1799")) == {"y0"}


# ---------------------------------------------------------------------------
# (3) Known, intended differences between old and new (documented)
# ---------------------------------------------------------------------------


class TestKnownDifferences:
    """The old filter and a single Has condition differ here on purpose.

    Old: event types in one set are OR-ed ("any of these"), birth/death years use
    the FIRST birth/death event and the first marriage with a year. New: separate
    Event_Conditions are AND-ed and a Has condition looks at ANY matching event.
    """

    def _multi(self) -> ProjectData:
        data = ProjectData()
        for pid in ("a", "b", "c", "d"):
            data.persons.append(_person(pid))
        # a: births 1800 and 1900 (first birth event decides for the old filter)
        data.events += [
            _individual_event("a", "birth", "1800"),
            Event(
                id="ev_a_birth2",
                type="birth",
                participants=[Participant(person_id="a", role="principal")],
                date=_date("1900"),
            ),
        ]
        # b: only a birth. c: birth and death. d: nothing.
        data.events.append(_individual_event("b", "birth", "1820"))
        data.events.append(_individual_event("c", "birth", "1820"))
        data.events.append(_individual_event("c", "death", "1880"))
        return data

    def test_second_event_counts_for_new_only(self) -> None:
        data = self._multi()
        # Old uses the first birth (1800); new matches any birth event (1900).
        assert _oracle(data, birth_year_from="1850") == set()
        assert _new(data, _has("birth", date_from="1850")) == {"a"}

    @pytest.mark.parametrize(
        ("event_types", "old_expected", "new_conditions_expected"),
        [
            # Old checkbox set is OR; two Has conditions are AND.
            ({"birth", "death"}, {"a", "b", "c"}, {"c"}),
            ({"death", "baptism"}, {"c"}, set()),
        ],
    )
    def test_checkbox_set_is_or_but_conditions_are_and(
        self, event_types, old_expected, new_conditions_expected
    ) -> None:
        data = self._multi()
        assert _oracle(data, event_types=event_types) == old_expected
        assert _new(data, *[_has(t) for t in sorted(event_types)]) == new_conditions_expected

    def test_no_bounds_means_no_date_restriction_in_old_but_any_event_in_new(self) -> None:
        data = self._multi()
        # Old: empty year range is neutral, so every person passes.
        assert _oracle(data, birth_year_from="", birth_year_to="") == {"a", "b", "c", "d"}
        # New: a Has birth condition without dates still requires a birth event.
        assert _new(data, _has("birth")) == {"a", "b", "c"}
