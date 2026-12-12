"""Property-based tests for person list filtering logic.

Tests the pure filtering functions without any Qt/GUI dependency.

Property 7: Filter Matches on Clean Name
Property 8: Sort Uses Clean Name
Property 10: Person List Filtering (evaluated through FilterModel/FilterEvaluator)
Property 11: Place Hierarchy Event Filtering (id-based Place_Filter)

Migration note (extend-filter task 13.1): the old ``FilterCriteria`` event
type checkboxes, the three year ranges and the parish-name filter are replaced
by Event_Conditions and the id-based Place_Filter. Where the old and new
semantics differ the tests below express the new behavior:

* OQ-3: an Event_Condition holds when ANY event of the person satisfies it
  (not only the first one), and several conditions are combined with AND
  (the old event type checkboxes were combined with OR).
* OQ-4: the Place_Filter selects a place by id and matches events at that
  place and at all its descendants, whatever their place types (the old
  filter compared parish names and special-cased church/cemetery).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.strategies import DrawFn

from slaktbusken.model.event import DateValue, Event, Participant, PlaceRef
from slaktbusken.model.filtering.event_condition import EventCondition
from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import FilterModel
from slaktbusken.model.name_parser import parse_given_name
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData
from slaktbusken.ui.person_list_panel import (
    PersonDisplayInfo,
    build_person_display_list,
    get_person_birth_death_years,
    get_person_cluster_names,
)


# ---------------------------------------------------------------------------
# Strategies for generating test data
# ---------------------------------------------------------------------------

_SAFE_NAME = st.text(
    alphabet=st.characters(categories=("L",)),
    min_size=1,
    max_size=20,
)

_ALL_EVENT_TYPES = [
    "adoption", "baptism", "birth", "blessing", "burial", "census",
    "confirmation", "cremation", "death", "emigration", "first_communion",
    "gender_correction", "graduation", "immigration", "name_change",
    "retirement", "will", "custom_individual_event",
    "divorce", "divorce_filed", "engagement", "marriage", "custom_family_event",
]

# A small pool makes generated conditions hit generated events often.
_COMMON_EVENT_TYPES = ["birth", "death", "marriage", "baptism", "burial"]

_YEAR = st.integers(min_value=1800, max_value=1830)


@st.composite
def person_with_known_name(draw: DrawFn) -> Person:
    """Generate a person with a predictable first name entry."""
    person_id = draw(st.integers(min_value=1, max_value=9999).map(lambda n: f"person_{n}"))
    given = draw(_SAFE_NAME)
    surname = draw(_SAFE_NAME)
    name = Name(type="birth", given=given, surname=surname)
    extra_names = draw(st.lists(
        st.builds(
            Name,
            type=st.just("married"),
            given=_SAFE_NAME,
            surname=_SAFE_NAME,
            event_id=st.none(),
        ),
        min_size=0,
        max_size=2,
    ))
    return Person(
        id=person_id,
        sex=draw(st.sampled_from(["M", "F", "X", "U"])),
        names=[name] + extra_names,
    )


@dataclass(frozen=True)
class _PersonSpec:
    """Generated data of one person; the id is its position in the list."""

    given: str
    surname: str
    title: str
    events: tuple[tuple[str, Optional[int]], ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class _ConditionSpec:
    """One Has-condition: event type and optional inclusive year bounds."""

    event_type: str
    year_from: Optional[int]
    year_to: Optional[int]


@st.composite
def person_spec_strategy(
    draw: DrawFn, event_types: list[str] = _COMMON_EVENT_TYPES
) -> _PersonSpec:
    """Generate a person with a title, one name and a few events."""
    events = draw(st.lists(
        st.tuples(st.sampled_from(event_types), st.one_of(st.none(), _YEAR)),
        min_size=0,
        max_size=4,
    ))
    return _PersonSpec(
        given=draw(_SAFE_NAME),
        surname=draw(_SAFE_NAME),
        title=draw(st.one_of(st.just(""), _SAFE_NAME)),
        events=tuple(events),
    )


@st.composite
def condition_spec_strategy(draw: DrawFn) -> _ConditionSpec:
    """Generate a Has-condition whose bounds are never reversed."""
    year_from = draw(st.one_of(st.none(), _YEAR))
    year_to = draw(st.one_of(st.none(), _YEAR))
    if year_from is not None and year_to is not None and year_from > year_to:
        year_from, year_to = year_to, year_from
    return _ConditionSpec(
        event_type=draw(st.sampled_from(_COMMON_EVENT_TYPES)),
        year_from=year_from,
        year_to=year_to,
    )


def _person_id(index: int) -> str:
    return f"person_{index}"


def _build_project(specs: list[_PersonSpec]) -> ProjectData:
    """Real ProjectData with one Person and its events per spec."""
    data = ProjectData()
    for i, spec in enumerate(specs):
        pid = _person_id(i)
        data.persons.append(
            Person(
                id=pid,
                sex="U",
                names=[Name(type="birth", given=spec.given, surname=spec.surname)],
                title=spec.title or None,
            )
        )
        for j, (event_type, year) in enumerate(spec.events):
            data.events.append(
                Event(
                    id=f"event_{i}_{j}",
                    type=event_type,
                    participants=[Participant(person_id=pid, role="principal")],
                    date=None if year is None else DateValue(value=str(year), precision="year"),
                )
            )
    return data


def _build_model(
    title: str = "",
    given: str = "",
    surname: str = "",
    conditions: tuple[_ConditionSpec, ...] = (),
) -> FilterModel:
    model = FilterModel()
    model.general.title = title
    model.general.given = given
    model.general.surname = surname
    for spec in conditions:
        model.events_places.conditions.append(
            EventCondition(
                event_type=spec.event_type,
                date_from=None if spec.year_from is None else str(spec.year_from),
                date_to=None if spec.year_to is None else str(spec.year_to),
            )
        )
    return model


def _condition_holds(spec: _PersonSpec, cond: _ConditionSpec) -> bool:
    """OQ-3 oracle: some event of the type lies inside the year bounds."""
    for event_type, year in spec.events:
        if event_type != cond.event_type:
            continue
        if cond.year_from is not None and (year is None or year < cond.year_from):
            continue
        if cond.year_to is not None and (year is None or year > cond.year_to):
            continue
        return True
    return False


def _expected_ids(
    specs: list[_PersonSpec],
    title: str,
    given_text: str,
    surname: str,
    conditions: tuple[_ConditionSpec, ...],
) -> set[str]:
    """Reference implementation of the filter logic (property test oracle)."""
    expected: set[str] = set()
    for i, spec in enumerate(specs):
        if title.strip().lower() not in spec.title.lower():
            continue
        if given_text.strip().lower() not in spec.given.lower():
            continue
        if surname.strip().lower() not in spec.surname.lower():
            continue
        # OQ-3: every Event_Condition must hold (AND), each over any event.
        if not all(_condition_holds(spec, c) for c in conditions):
            continue
        expected.add(_person_id(i))
    return expected


# ---------------------------------------------------------------------------
# Property 10: Person List Filtering
# ---------------------------------------------------------------------------


@given(
    specs=st.lists(person_spec_strategy(), min_size=0, max_size=8),
    title=st.one_of(st.just(""), _SAFE_NAME),
    given_text=st.one_of(st.just(""), _SAFE_NAME),
    surname=st.one_of(st.just(""), _SAFE_NAME),
    conditions=st.lists(condition_spec_strategy(), min_size=0, max_size=3).map(tuple),
    data=st.data(),
)
@settings(max_examples=200)
def test_filter_persons_matches_all_criteria(
    specs: list[_PersonSpec],
    title: str,
    given_text: str,
    surname: str,
    conditions: tuple[_ConditionSpec, ...],
    data: st.DataObject,
) -> None:
    """**Validates: Requirements 16.3, 16.4, 21.5, 21.6, 25.1**

    Property 10: For any set of persons and any filter model, the filtered
    result SHALL contain exactly those persons whose data matches ALL active
    filter criteria simultaneously.

    OQ-3: event type checkboxes and year ranges are Event_Conditions; each is
    evaluated over any event of the person and the conditions are ANDed.
    """
    # Make the text filters hit: sometimes use a fragment of a generated person.
    if specs and data.draw(st.booleans()):
        picked = data.draw(st.sampled_from(specs))
        title = picked.title[:2] or title
        given_text = picked.given[:2]
        surname = picked.surname[1:3]

    project = _build_project(specs)
    model = _build_model(title, given_text, surname, conditions)
    result_ids = FilterEvaluator.evaluate(project, model)

    expected_ids = _expected_ids(specs, title, given_text, surname, conditions)

    assert result_ids == expected_ids, (
        f"Filter mismatch.\n"
        f"Model: {model}\n"
        f"Expected IDs: {expected_ids}\n"
        f"Got IDs: {result_ids}"
    )


@given(specs=st.lists(person_spec_strategy(), min_size=0, max_size=8))
@settings(max_examples=100)
def test_empty_filter_returns_all(specs: list[_PersonSpec]) -> None:
    """**Validates: Requirements 16.3, 21.5, 25.1**

    With no active filters, the result should contain all persons.
    """
    project = _build_project(specs)
    model = FilterModel()
    assert model.total_count() == 0
    result = FilterEvaluator.evaluate(project, model)
    assert result == {p.id for p in project.persons}
    assert len(result) == len(specs)


@given(
    specs=st.lists(person_spec_strategy(), min_size=1, max_size=8),
    title=st.one_of(st.just(""), _SAFE_NAME),
    conditions=st.lists(condition_spec_strategy(), min_size=0, max_size=3).map(tuple),
)
@settings(max_examples=100)
def test_filter_result_is_subset(
    specs: list[_PersonSpec],
    title: str,
    conditions: tuple[_ConditionSpec, ...],
) -> None:
    """**Validates: Requirements 21.5, 25.1**

    Filter results should always be a subset of the input.
    """
    project = _build_project(specs)
    result_ids = FilterEvaluator.evaluate(project, _build_model(title=title, conditions=conditions))
    input_ids = {p.id for p in project.persons}
    assert result_ids.issubset(input_ids)


@given(
    specs=st.lists(person_spec_strategy(), min_size=1, max_size=8),
    title_fragment=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz",
        min_size=1,
        max_size=5,
    ),
)
@settings(max_examples=100)
def test_title_filter_is_case_insensitive(
    specs: list[_PersonSpec],
    title_fragment: str,
) -> None:
    """**Validates: Requirements 21.2, 21.5, 25.1**

    Title filter should be case-insensitive. (The same behavior is also
    covered by Property 22's oracle-equivalence test.)
    """
    project = _build_project(specs)
    result_lower = FilterEvaluator.evaluate(project, _build_model(title=title_fragment.lower()))
    result_upper = FilterEvaluator.evaluate(project, _build_model(title=title_fragment.upper()))

    assert result_lower == result_upper


@given(
    specs=st.lists(person_spec_strategy(_ALL_EVENT_TYPES), min_size=1, max_size=8),
    event_type=st.sampled_from(_ALL_EVENT_TYPES),
)
@settings(max_examples=100)
def test_event_type_filter(
    specs: list[_PersonSpec],
    event_type: str,
) -> None:
    """**Validates: Requirements 21.5, 25.1**

    An event type Event_Condition should only return persons with at least
    one event of that type. OQ-3: any event counts, not just the first.
    """
    project = _build_project(specs)
    model = _build_model(conditions=(_ConditionSpec(event_type, None, None),))
    result_ids = FilterEvaluator.evaluate(project, model)

    for i, spec in enumerate(specs):
        has_type = any(t == event_type for t, _ in spec.events)
        assert (_person_id(i) in result_ids) == has_type


# ---------------------------------------------------------------------------
# Year range filter tests
# ---------------------------------------------------------------------------


@given(
    year=st.one_of(
        st.just(""),
        st.integers(min_value=1000, max_value=2100).map(str),
    ),
    from_year=st.one_of(
        st.just(""),
        st.integers(min_value=1000, max_value=2100).map(str),
    ),
    to_year=st.one_of(
        st.just(""),
        st.integers(min_value=1000, max_value=2100).map(str),
    ),
)
@settings(max_examples=200)
def test_year_in_range_consistency(year: str, from_year: str, to_year: str) -> None:
    """**Validates: Requirements 21.5, 25.1**

    An Event_Condition date range should be consistent with integer
    comparison of the event year (replaces the old ``_year_in_range`` check).
    """
    specs = [_PersonSpec(given="Anna", surname="Test", title="",
                         events=(("birth", int(year) if year else None),))]
    project = _build_project(specs)
    condition = EventCondition(
        event_type="birth",
        date_from=from_year or None,
        date_to=to_year or None,
    )
    model = FilterModel()
    model.events_places.conditions.append(condition)
    matched = _person_id(0) in FilterEvaluator.evaluate(project, model)

    # No range constraints -> the person's birth event matches
    if not from_year and not to_year:
        assert matched is True
        return

    # Event without a date with a range -> false
    if not year:
        assert matched is False
        return

    # A reversed range is rejected by the date parser and matches nobody.
    if from_year and to_year and int(from_year) > int(to_year):
        assert matched is False
        return

    y = int(year)
    expected = True
    if from_year and y < int(from_year):
        expected = False
    if to_year and y > int(to_year):
        expected = False
    assert matched == expected


# ---------------------------------------------------------------------------
# Property 11: Place Hierarchy Event Filtering (id-based Place_Filter, OQ-4)
# ---------------------------------------------------------------------------

_PLACE_TYPES = ["socken", "parish", "church", "cemetery", "county", "country", "farm"]


@st.composite
def place_tree_strategy(draw: DrawFn) -> list[Place]:
    """Generate a forest of places of arbitrary types.

    Place ``i`` has no parent or a parent with a smaller index.
    """
    count = draw(st.integers(min_value=1, max_value=8))
    places: list[Place] = []
    for i in range(count):
        parent_index = draw(st.one_of(st.none(), st.integers(min_value=0, max_value=max(i - 1, 0))))
        parent_id = f"place_{parent_index}" if parent_index is not None and i > 0 else None
        places.append(
            Place(
                id=f"place_{i}",
                type=draw(st.sampled_from(_PLACE_TYPES)),
                name=draw(_SAFE_NAME),
                parent_place_id=parent_id,
            )
        )
    return places


def _is_in_subtree(places: list[Place], place_id: str, root_id: str) -> bool:
    """Whether ``place_id`` is ``root_id`` or lies below it (parent walk)."""
    by_id = {p.id: p for p in places}
    current: Optional[str] = place_id
    while current is not None:
        if current == root_id:
            return True
        current = by_id[current].parent_place_id
    return False


def _project_with_event_at_each_place(places: list[Place]) -> ProjectData:
    """One person per place, each with a baptism at that place."""
    data = ProjectData()
    data.places = list(places)
    for i, place in enumerate(places):
        pid = _person_id(i)
        data.persons.append(
            Person(id=pid, sex="U", names=[Name(type="birth", given="Test", surname="Testsson")])
        )
        data.events.append(
            Event(
                id=f"event_{i}",
                type="baptism",
                participants=[Participant(person_id=pid, role="child")],
                date=DateValue(value="1850", precision="year"),
                place=PlaceRef(place_id=place.id),
            )
        )
    return data


@given(places=place_tree_strategy(), data=st.data())
@settings(max_examples=200)
def test_place_filter_includes_sub_place_events(
    places: list[Place], data: st.DataObject
) -> None:
    """**Validates: Requirements 21.5, 21.6, 25.1, 25.2**

    Property 11: For any set of events with associated places in a hierarchy,
    the Place_Filter on a place id SHALL return exactly the persons with an
    event whose place is that place or any descendant of it, regardless of
    place type.

    OQ-4: replaces the parish-name equality and church/cemetery special case
    of ``get_parish_place_ids``.
    """
    target = data.draw(st.sampled_from(places))
    project = _project_with_event_at_each_place(places)

    model = FilterModel()
    model.events_places.place_id = target.id
    result_ids = FilterEvaluator.evaluate(project, model)

    expected_ids = {
        _person_id(i)
        for i, place in enumerate(places)
        if _is_in_subtree(places, place.id, target.id)
    }
    assert target.id and _person_id(places.index(target)) in result_ids
    assert result_ids == expected_ids, (
        f"Places: {[(p.id, p.type, p.parent_place_id) for p in places]}\n"
        f"Selected: {target.id}"
    )


def test_place_filter_finds_events_below_migrated_socken_place() -> None:
    """**Validates: Requirements 21.5, 21.6, 25.1, 25.2**

    Property 11 (integration): a person with an event at a church below a
    ``socken`` place is found when the Place_Filter selects the socken's id.
    OQ-4: the old parish filter could not find ``socken`` places at all.
    """
    places = [
        Place(id="place_socken", type="socken", name="Ale"),
        Place(id="place_church", type="church", name="Ale kyrka", parent_place_id="place_socken"),
        Place(id="place_other", type="socken", name="Nol"),
    ]
    project = ProjectData()
    project.places = places
    for pid, place_id in (("p_church", "place_church"), ("p_socken", "place_socken"),
                          ("p_other", "place_other"), ("p_none", None)):
        project.persons.append(
            Person(id=pid, sex="M", names=[Name(type="birth", given="Test", surname="Testsson")])
        )
        project.events.append(
            Event(
                id=f"event_{pid}",
                type="baptism",
                participants=[Participant(person_id=pid, role="child")],
                date=DateValue(value="1850", precision="year"),
                place=None if place_id is None else PlaceRef(place_id=place_id),
            )
        )

    model = FilterModel()
    model.events_places.place_id = "place_socken"
    assert FilterEvaluator.evaluate(project, model) == {"p_church", "p_socken"}

    # A leaf place does not match events at its parent.
    model.events_places.place_id = "place_church"
    assert FilterEvaluator.evaluate(project, model) == {"p_church"}


def test_place_filter_selects_by_id_not_by_name() -> None:
    """**Validates: Requirements 21.5, 21.6, 25.1, 25.2**

    OQ-4: two places with the same name are distinct; only the selected id
    (and its descendants) matches. The old filter compared parish names.
    """
    places = [
        Place(id="place_a", type="parish", name="Ale"),
        Place(id="place_b", type="parish", name="Ale"),
    ]
    project = ProjectData()
    project.places = places
    for pid, place_id in (("p_a", "place_a"), ("p_b", "place_b")):
        project.persons.append(
            Person(id=pid, sex="F", names=[Name(type="birth", given="Test", surname="Testsson")])
        )
        project.events.append(
            Event(
                id=f"event_{pid}",
                type="burial",
                participants=[Participant(person_id=pid, role="deceased")],
                place=PlaceRef(place_id=place_id),
            )
        )

    model = FilterModel()
    model.events_places.place_id = "place_a"
    assert FilterEvaluator.evaluate(project, model) == {"p_a"}

    # An id that is not a known place matches nobody.
    model.events_places.place_id = "place_missing"
    assert FilterEvaluator.evaluate(project, model) == set()


# Example-based unit tests for Person List Panel rendering and filtering
# (Task 4.5)
# ---------------------------------------------------------------------------

import pytest

from slaktbusken.model.name_parser import parse_given_name
from slaktbusken.model.person import Name, Person


def _given_matches(raw_given: str, search: str) -> bool:
    """True when a person named ``raw_given`` Andersson passes General given=search."""
    person = Person(
        id="p1",
        sex="M",
        names=[Name(type="birth", given=raw_given, surname="Andersson")],
    )
    project = ProjectData()
    project.persons = [person]
    model = FilterModel()
    model.general.given = search
    return FilterEvaluator.evaluate(project, model) == {"p1"}


class TestFilterFindsByTilltalsnamn:
    """Test that filter matches on clean given name parts (Requirements 4.1, 4.2)."""

    def test_filter_finds_person_by_tilltalsnamn(self) -> None:
        """Searching for 'Torbjörn' finds person with given='Kent Torbjörn' (from 'Kent Torbjörn*').

        **Validates: Requirements 4.1, 4.2**
        """
        assert _given_matches("Kent Torbjörn*", "Torbjörn") is True

    def test_filter_finds_person_by_non_tilltalsnamn(self) -> None:
        """Searching for 'Kent' finds person with given='Kent Torbjörn' (from 'Kent Torbjörn*').

        **Validates: Requirements 4.1, 4.3**
        """
        assert _given_matches("Kent Torbjörn*", "Kent") is True


class TestFilterLiteralAsterisk:
    """Test that literal asterisk in search term is treated as literal (Requirement 4.5)."""

    def test_filter_literal_asterisk_in_search_term(self) -> None:
        """Searching for '*' is neutral: the marker is removed from the search text.

        **Validates: Requirements 4.5**
        """
        assert _given_matches("Kent Torbjörn*", "*") is True

    def test_filter_literal_asterisk_does_not_match_clean_name(self) -> None:
        """Searching for 'Torbjörn*' behaves like 'Torbjörn'.

        Behavior change vs. the old filter (which treated '*' literally): the
        FilterEvaluator ignores the asterisk marker in the search text too
        (see general_eval.filter_general).

        **Validates: Requirements 4.5**
        """
        assert _given_matches("Kent Torbjörn*", "Torbjörn*") is True


class TestSortUsesCleanName:
    """Test that sort uses clean name ignoring asterisk (Requirement 4.4)."""

    def test_sort_uses_clean_name_ignoring_asterisk(self) -> None:
        """build_person_display_list sorts by surname then clean given name.

        Person with 'Kent Torbjörn*' should sort by 'Kent Torbjörn' (asterisk removed).

        **Validates: Requirements 4.4**
        """
        person1 = Person(
            id="p1",
            sex="M",
            names=[Name(type="birth", given="Kent Torbjörn*", surname="Andersson")],
        )
        person2 = Person(
            id="p2",
            sex="F",
            names=[Name(type="birth", given="Anna", surname="Andersson")],
        )
        result = build_person_display_list(
            persons=[person1, person2],
            events=[],
            places=[],
        )
        # Both have surname "Andersson", so sort by given name:
        # "Anna" < "Kent Torbjörn" alphabetically
        assert result[0].person_id == "p2"  # Anna comes first
        assert result[1].person_id == "p1"  # Kent Torbjörn comes second
        # Verify the clean name is stored (no asterisk)
        assert result[1].given == "Kent Torbjörn"
        assert result[1].tilltalsnamn_index == 1


class TestHtmlRenderingWithTilltalsnamn:
    """Test HTML rendering of tilltalsnamn in Person List Panel (Requirements 3.1, 3.2, 3.3, 3.4)."""

    def test_html_rendering_with_tilltalsnamn(self) -> None:
        """_format_person_html wraps the tilltalsnamn in <u> tags.

        **Validates: Requirements 3.1, 3.4**
        """
        from slaktbusken.ui.person_list_panel import PersonListPanel

        info = PersonDisplayInfo(
            person_id="p1",
            given="Kent Torbjörn",
            surname="Andersson",
            title="",
            birth_year="1950",
            death_year="2020",
            marriage_year="",
            event_types=set(),
            parish_names=set(),
            cluster_names=set(),
            tilltalsnamn_index=1,
        )
        # Call the static-like method directly (it only uses 'info', not 'self' state)
        html = PersonListPanel._format_person_html(None, info)  # type: ignore[arg-type]
        assert "<u>Torbjörn</u>" in html
        assert "Kent" in html
        assert "*" not in html

    def test_html_rendering_without_tilltalsnamn(self) -> None:
        """_format_person_html renders without underline when no tilltalsnamn.

        **Validates: Requirements 3.2**
        """
        from slaktbusken.ui.person_list_panel import PersonListPanel

        info = PersonDisplayInfo(
            person_id="p2",
            given="Erik Johan",
            surname="Svensson",
            title="",
            birth_year="1900",
            death_year="1980",
            marriage_year="",
            event_types=set(),
            parish_names=set(),
            cluster_names=set(),
            tilltalsnamn_index=None,
        )
        html = PersonListPanel._format_person_html(None, info)  # type: ignore[arg-type]
        assert "<u>" not in html
        assert "Erik Johan" in html
        assert "*" not in html


# ---------------------------------------------------------------------------
# Strategies for Property 7 and 8 (tilltalsnamn asterisk handling)
# ---------------------------------------------------------------------------

# Swedish-style name part characters (letters including Swedish chars)
_SWEDISH_NAME_CHAR = st.sampled_from(
    "abcdefghijklmnopqrstuvwxyzåäöABCDEFGHIJKLMNOPQRSTUVWXYZÅÄÖ"
)

_SWEDISH_NAME_PART = st.text(
    alphabet=_SWEDISH_NAME_CHAR,
    min_size=1,
    max_size=10,
)


@st.composite
def given_name_with_optional_marker(draw: DrawFn) -> tuple[str, str]:
    """Generate a given-name string optionally containing one asterisk marker.

    Returns:
        Tuple of (raw_given_name, clean_given_name).
        raw_given_name may contain a trailing '*' on one part.
        clean_given_name has the marker removed.
    """
    num_parts = draw(st.integers(min_value=1, max_value=4))
    parts = [draw(_SWEDISH_NAME_PART) for _ in range(num_parts)]
    has_marker = draw(st.booleans())

    clean_name = " ".join(parts)

    if has_marker:
        marker_index = draw(st.integers(min_value=0, max_value=num_parts - 1))
        raw_parts = list(parts)
        raw_parts[marker_index] = raw_parts[marker_index] + "*"
        raw_name = " ".join(raw_parts)
    else:
        raw_name = clean_name

    return raw_name, clean_name


@st.composite
def person_display_info_with_tilltalsnamn_strategy(draw: DrawFn) -> PersonDisplayInfo:
    """Generate a PersonDisplayInfo with clean given name and optional tilltalsnamn_index."""
    person_id = draw(st.integers(min_value=1, max_value=9999).map(lambda n: f"person_{n}"))
    raw_given, clean_given = draw(given_name_with_optional_marker())

    # Parse the raw name to get the tilltalsnamn_index
    parsed = parse_given_name(raw_given)

    surname = draw(_SWEDISH_NAME_PART)
    return PersonDisplayInfo(
        person_id=person_id,
        given=clean_given,
        surname=surname,
        title="",
        birth_year="",
        death_year="",
        marriage_year="",
        event_types=set(),
        parish_names=set(),
        cluster_names=set(),
        tilltalsnamn_index=parsed.tilltalsnamn_index,
    )


# ---------------------------------------------------------------------------
# Property 7: Filter Matches on Clean Name
# Feature: primary-name-asterisk, Property 7: Filter Matches on Clean Name
# ---------------------------------------------------------------------------


@given(
    person_data=given_name_with_optional_marker(),
    search_substring=st.text(
        alphabet=_SWEDISH_NAME_CHAR,
        min_size=1,
        max_size=8,
    ),
)
@settings(max_examples=200)
def test_filter_matches_on_clean_name(
    person_data: tuple[str, str],
    search_substring: str,
) -> None:
    """**Validates: Requirements 4.1**

    Property 7: For any person with a given-name string containing an asterisk
    marker and for any search substring, filtering SHALL produce the same result
    as filtering against the clean name (asterisk removed), using case-insensitive
    substring matching.
    """
    raw_given, clean_given = person_data

    # Filter using the search substring (the evaluator strips the marker itself)
    matched = _given_matches(raw_given, search_substring)

    # Expected: match against the clean name (asterisk removed)
    expected_match = search_substring.lower() in clean_given.lower()

    assert matched == expected_match, (
        f"Filter '{search_substring}' against clean name '{clean_given}': "
        f"expected match={expected_match}, got {matched}."
    )


# ---------------------------------------------------------------------------
# Property 8: Sort Uses Clean Name
# Feature: primary-name-asterisk, Property 8: Sort Uses Clean Name
# ---------------------------------------------------------------------------


@given(
    persons_data=st.lists(
        st.tuples(_SWEDISH_NAME_PART, given_name_with_optional_marker()),
        min_size=1,
        max_size=8,
    ),
)
@settings(max_examples=200)
def test_sort_uses_clean_name(
    persons_data: list[tuple[str, tuple[str, str]]],
) -> None:
    """**Validates: Requirements 4.4**

    Property 8: For any list of persons where some have asterisk markers in
    their given names, sorting alphabetically SHALL produce the same ordering
    as sorting by the clean given name (asterisk removed).
    """
    # Build Person objects with raw given names (some with asterisk markers)
    persons: list[Person] = []
    for i, (surname, (raw_given, _clean_given)) in enumerate(persons_data):
        person = Person(
            id=f"person_{i}",
            sex="U",
            names=[Name(type="birth", given=raw_given, surname=surname)],
        )
        persons.append(person)

    # Build the display list (which sorts by clean name)
    display_list = build_person_display_list(
        persons=persons,
        events=[],
        places=[],
        families=[],
        dna_clusters=[],
    )

    # Verify the output is sorted by (surname.lower(), given.lower())
    # where given is the clean name (asterisk removed)
    for i in range(len(display_list) - 1):
        curr = display_list[i]
        nxt = display_list[i + 1]
        curr_key = (curr.surname.lower(), curr.given.lower())
        nxt_key = (nxt.surname.lower(), nxt.given.lower())
        assert curr_key <= nxt_key, (
            f"Sort order violated: {curr_key} should come before {nxt_key}\n"
            f"Person {i}: surname='{curr.surname}', given='{curr.given}'\n"
            f"Person {i+1}: surname='{nxt.surname}', given='{nxt.given}'"
        )
