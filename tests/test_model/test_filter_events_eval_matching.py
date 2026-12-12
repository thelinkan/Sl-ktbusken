"""Property tests for Place_Filter and Event_Condition matching (extend-filter, task 4.5).

Each property compares ``filter_events_places`` against a naive reference
written straight from the rules.
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.event import DateValue, Event, Participant, PlaceRef, SourceRef
from slaktbusken.model.family import Family, FamilyPartner
from slaktbusken.model.filtering.event_condition import EventCondition
from slaktbusken.model.filtering.events_eval import filter_events_places
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import EventsPlacesSettings
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData

PERSONS = ["p0", "p1", "p2"]
PLACES = [f"pl{i}" for i in range(6)]
TYPES = ["birth", "death", "marriage"]
YEARS = [1800, 1850, 1900]
CAUSES = [None, "", "  ", "Cancer", "lung cancer", "Fall"]


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------


@st.composite
def _places(draw):
    """Places with arbitrary parents (cycles, self-parents, shared names)."""
    result = []
    for pid in PLACES:
        parent = draw(st.sampled_from([None, *PLACES]))
        name = draw(st.sampled_from(["Same", "Other", pid]))
        result.append(Place(id=pid, type="ort", name=name, parent_place_id=parent))
    return result


def _refs(count: int, prefix: str) -> list[SourceRef]:
    return [SourceRef(source_id=f"{prefix}{i}", quality="primary") for i in range(count)]


@st.composite
def _event_spec(draw):
    return {
        "type": draw(st.sampled_from(TYPES)),
        "year": draw(st.sampled_from([None, *YEARS])),
        "place": draw(st.sampled_from([None, *PLACES])),
        "participants": draw(st.lists(st.sampled_from(PERSONS), max_size=3)),
        "family_partner": draw(st.sampled_from([None, *PERSONS])),
        "event_cites": draw(st.integers(0, 2)),
        "date_cites": draw(st.integers(0, 2)),
        "place_cites": draw(st.integers(0, 2)),
        "cause": draw(st.sampled_from(CAUSES)),
    }


def _build_project(places: list[Place], specs: list[dict]) -> ProjectData:
    data = ProjectData()
    data.persons = [
        Person(id=p, sex="unknown", names=[Name(type="birth", given=p, surname="S")])
        for p in PERSONS
    ]
    data.places = places
    families: dict[str, Family] = {}
    for index, spec in enumerate(specs):
        eid = f"e{index}"
        date = None
        if spec["year"] is not None:
            date = DateValue(
                value=f"{spec['year']}-06-15",
                precision="day",
                source_refs=_refs(spec["date_cites"], "d"),
            )
        place = None
        if spec["place"] is not None:
            place = PlaceRef(place_id=spec["place"], source_refs=_refs(spec["place_cites"], "p"))
        data.events.append(
            Event(
                id=eid,
                type=spec["type"],
                participants=[Participant(person_id=p, role="principal") for p in spec["participants"]],
                date=date,
                place=place,
                cause_of_death=spec["cause"],
                source_refs=_refs(spec["event_cites"], "e"),
            )
        )
        partner = spec["family_partner"]
        if partner is not None:
            family = families.setdefault(
                partner,
                Family(
                    id=f"f_{partner}",
                    partners=[FamilyPartner(person_id=partner, role="partner")],
                    children=[],
                ),
            )
            family.event_ids.append(eid)
    data.families = list(families.values())
    return data


_condition_type = st.sampled_from(["has", "missing", "multiple"])
_event_type = st.sampled_from(["all", *TYPES])


@st.composite
def _condition(draw):
    year_from = draw(st.sampled_from([None, *YEARS]))
    year_to = draw(st.sampled_from([None, *YEARS]))
    if year_from is not None and year_to is not None and year_from > year_to:
        year_from, year_to = year_to, year_from
    return EventCondition(
        condition_type=draw(_condition_type),
        event_type=draw(_event_type),
        date_from=None if year_from is None else str(year_from),
        date_to=None if year_to is None else str(year_to),
        place_option=draw(st.sampled_from(["empty", "has", "missing", "specific"])),
        place_id=draw(st.sampled_from([None, *PLACES])),
        source_option=draw(st.sampled_from(["all", "has", "missing"])),
        cause_of_death_option=draw(st.sampled_from(["all", "has", "missing", "specific"])),
        cause_of_death_text=draw(st.sampled_from(["", "cancer", "FALL", "xyz"])),
    )


# ---------------------------------------------------------------------------
# Naive reference
# ---------------------------------------------------------------------------


def _ref_person_events(data: ProjectData, person_id: str) -> list[Event]:
    ids: set[str] = set()
    for event in data.events:
        if any(p.person_id == person_id for p in event.participants):
            ids.add(event.id)
    for family in data.families:
        if any(p.person_id == person_id for p in family.partners):
            ids.update(family.event_ids)
    return [e for e in data.events if e.id in ids]


def _ref_in_subtree(places: list[Place], place_id: str, selected: str) -> bool:
    """Whether ``place_id`` equals ``selected`` or reaches it via parent links."""
    parents = {p.id: p.parent_place_id for p in places}
    current: str | None = place_id
    seen: set[str] = set()
    while current is not None and current not in seen:
        if current == selected:
            return True
        seen.add(current)
        current = parents.get(current)
    return False


def _ref_citation_count(event: Event) -> int:
    count = len(event.source_refs)
    if event.date is not None:
        count += len(event.date.source_refs)
    if event.place is not None:
        count += len(event.place.source_refs)
    if event.from_place is not None:
        count += len(event.from_place.source_refs)
    return count


def _ref_single_event_ok(data: ProjectData, cond: EventCondition, event: Event) -> bool:
    if cond.event_type != "all" and event.type != cond.event_type:
        return False
    # date
    low = int(cond.date_from) if cond.date_from else None
    high = int(cond.date_to) if cond.date_to else None
    if low is not None or high is not None:
        if event.date is None:
            return False
        year = int(event.date.value[:4])
        if low is not None and year < low:
            return False
        if high is not None and year > high:
            return False
    # place
    if cond.place_option == "has" and event.place is None:
        return False
    if cond.place_option == "missing" and event.place is not None:
        return False
    if cond.place_option == "specific" and cond.place_id is not None:
        if event.place is None or not _ref_in_subtree(
            data.places, event.place.place_id, cond.place_id
        ):
            return False
    # source
    cites = _ref_citation_count(event)
    if cond.source_option == "has" and cites == 0:
        return False
    if cond.source_option == "missing" and cites != 0:
        return False
    # cause of death (death events only)
    if event.type == "death" and cond.event_type == "death":
        cause = (event.cause_of_death or "").strip()
        if cond.cause_of_death_option == "has" and not cause:
            return False
        if cond.cause_of_death_option == "missing" and cause:
            return False
        needle = cond.cause_of_death_text.strip()
        if cond.cause_of_death_option == "specific" and needle:
            if needle.casefold() not in cause.casefold():
                return False
    return True


def _ref_condition(data: ProjectData, cond: EventCondition, events: list[Event]) -> bool:
    of_type = [e for e in events if cond.event_type == "all" or e.type == cond.event_type]
    if cond.condition_type == "has":
        return any(_ref_single_event_ok(data, cond, e) for e in events)
    if cond.condition_type == "missing":
        return len(of_type) == 0
    # multiple: >= 2 distinct event ids of one single type
    for type_ in TYPES:
        if len({e.id for e in of_type if e.type == type_}) >= 2:
            return True
    return False


def _run(data: ProjectData, place_id, conditions) -> set[str]:
    ctx = EvaluationContext(data)
    return filter_events_places(
        ctx, EventsPlacesSettings(place_id=place_id, conditions=conditions), set(PERSONS)
    )


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------


@settings(max_examples=150, deadline=None)
@given(
    places=_places(),
    specs=st.lists(_event_spec(), max_size=6),
    selected=st.sampled_from(PLACES),
)
def test_place_filter_matches_selected_place_and_descendants(places, specs, selected) -> None:
    """Feature: extend-filter, Property 11: Place_Filter matches the selected place and all its descendants, cycle-safe

    **Validates: Requirements 9.5, 9.7, 9.9, 9.10**
    """
    data = _build_project(places, specs)
    expected = {
        p
        for p in PERSONS
        if any(
            e.place is not None and _ref_in_subtree(places, e.place.place_id, selected)
            for e in _ref_person_events(data, p)
        )
    }
    assert _run(data, selected, []) == expected


@settings(max_examples=150, deadline=None)
@given(places=_places(), specs=st.lists(_event_spec(), max_size=6), cond=_condition())
def test_event_condition_requirements_satisfied_by_one_event(places, specs, cond) -> None:
    """Feature: extend-filter, Property 12: Event_Condition requirements are satisfied by one single event

    **Validates: Requirements 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.11**
    """
    data = _build_project(places, specs)
    expected = {
        p for p in PERSONS if _ref_condition(data, cond, _ref_person_events(data, p))
    }
    assert _run(data, None, [cond]) == expected


@settings(max_examples=150, deadline=None)
@given(
    places=_places(),
    specs=st.lists(_event_spec(), max_size=6),
    conds=st.lists(_condition(), min_size=2, max_size=4),
    selected=st.sampled_from([None, *PLACES]),
)
def test_several_conditions_combine_by_and(places, specs, conds, selected) -> None:
    """Feature: extend-filter, Property 13: Several active Event_Conditions combine by AND, independently satisfiable

    **Validates: Requirements 9.5, 11.10, 11.11**
    """
    data = _build_project(places, specs)
    expected = set()
    for p in PERSONS:
        events = _ref_person_events(data, p)
        if selected is not None and not any(
            e.place is not None and _ref_in_subtree(places, e.place.place_id, selected)
            for e in events
        ):
            continue
        if all(_ref_condition(data, c, events) for c in conds):
            expected.add(p)
    assert _run(data, selected, conds) == expected
