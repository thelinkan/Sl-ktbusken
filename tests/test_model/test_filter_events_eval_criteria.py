"""Property tests for the date, place, source and cause-of-death parts of an
Event_Condition (extend-filter Properties 14-17).

References are written naively from the rules, independently of the code
under test (only ``date_bounds`` is shared, as the rules define matching over
Date_Bounds).
"""

from __future__ import annotations

import calendar as _cal
from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.date_semantics import CALENDARS, QUALIFIERS, date_bounds
from slaktbusken.model.event import (
    DateValue,
    Event,
    Participant,
    PlaceRef,
    SourceRef,
)
from slaktbusken.model.event_citations import event_citations
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.event_condition import EventCondition
from slaktbusken.model.filtering.events_eval import filter_events_places
from slaktbusken.model.filtering.filter_model import EventsPlacesSettings
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _event(i: int, etype: str = "birth", person: str | None = None, **kw) -> Event:
    return Event(
        id=f"e{i}",
        type=etype,
        participants=[Participant(person or f"p{i}", "main")],
        **kw,
    )


def _run(events: list[Event], conditions: list[EventCondition], places=()) -> set[str]:
    data = ProjectData()
    data.events = list(events)
    data.places = list(places)
    candidates = {p.person_id for e in events for p in e.participants}
    return filter_events_places(
        EvaluationContext(data), EventsPlacesSettings(conditions=conditions), candidates
    )


# ---------------------------------------------------------------------------
# Property 14: date range
# ---------------------------------------------------------------------------

_YEARS = st.integers(1695, 1720)


@st.composite
def _iso(draw, precision=None):
    year = draw(_YEARS)
    precision = precision or draw(st.sampled_from(["year", "month", "day"]))
    if precision == "year":
        return f"{year:04d}"
    month = draw(st.integers(1, 12))
    if precision == "month":
        return f"{year:04d}-{month:02d}"
    day = draw(st.integers(1, 28))  # real in both calendars
    return f"{year:04d}-{month:02d}-{day:02d}"


@st.composite
def _date_values(draw):
    qualifier = draw(st.sampled_from(QUALIFIERS))
    cal = draw(st.sampled_from(CALENDARS))
    if qualifier == "unparsed":
        return DateValue(value="", precision="approximate", qualifier="unparsed",
                         original_text="omkring jul", calendar=cal)
    value = draw(_iso())
    if draw(st.integers(0, 15)) == 0:
        value = ""  # unusable value
    precision = {4: "year", 7: "month", 10: "day"}.get(len(value), "year")
    value_to = None
    if qualifier in ("between", "from_to") and draw(st.integers(0, 9)) != 0:
        value_to = draw(_iso())
    if qualifier != "exact":
        precision = "approximate"
    return DateValue(value=value, precision=precision, qualifier=qualifier,
                     value_to=value_to, calendar=cal, original_text="x")


def _filter_text(draw):
    """(text or None, first-day, last-day) for one filter side."""
    if draw(st.booleans()):
        return None, None, None
    text = draw(_iso())
    parts = [int(x) for x in text.split("-")]
    y = parts[0]
    if len(parts) == 1:
        return text, date(y, 1, 1), date(y, 12, 31)
    m = parts[1]
    if len(parts) == 2:
        return text, date(y, m, 1), date(y, m, _cal.monthrange(y, m)[1])
    return text, date(y, m, parts[2]), date(y, m, parts[2])


@st.composite
def _filters(draw):
    f_text, f_first, _ = _filter_text(draw)
    t_text, _, t_last = _filter_text(draw)
    if f_first is not None and t_last is not None and f_first > t_last:
        f_text, f_first, t_text, t_last = None, None, t_text, t_last
    return f_text, f_first, t_text, t_last


def _ref_date_match(dv, lo, hi) -> bool:
    if lo is None and hi is None:
        return True
    if dv is None:
        return False
    b = date_bounds(dv)
    if not b.known:
        return False
    ev_lo = b.earliest if b.earliest is not None else date.min
    ev_hi = b.latest if b.latest is not None else date.max
    q_lo = lo if lo is not None else date.min
    q_hi = hi if hi is not None else date.max
    return ev_lo <= q_hi and q_lo <= ev_hi


@settings(max_examples=200, deadline=None)
@given(dvs=st.lists(st.one_of(st.none(), _date_values()), min_size=1, max_size=8), flt=_filters())
def test_property_14_date_range_follows_overlap_rule(dvs, flt) -> None:
    """Feature: extend-filter, Property 14: Date range matching follows the overlap rule over Date_Bounds

    **Validates: Requirements 12.2, 12.3, 12.4, 12.5, 12.7, 12.8, 12.9, 12.10, 12.14, 12.15**
    """
    f_text, lo, t_text, hi = flt
    events = [_event(i, date=dv) for i, dv in enumerate(dvs)]
    cond = EventCondition(date_from=f_text, date_to=t_text)
    result = _run(events, [cond])
    expected = {f"p{i}" for i, dv in enumerate(dvs) if _ref_date_match(dv, lo, hi)}
    assert result == expected


@settings(max_examples=150, deadline=None)
@given(
    first=st.dates(date(1695, 1, 1), date(1720, 12, 31)),
    lo=st.one_of(st.none(), st.dates(date(1695, 1, 1), date(1720, 12, 31))),
    hi=st.one_of(st.none(), st.dates(date(1695, 1, 1), date(1720, 12, 31))),
)
def test_property_14_exact_gregorian_day_inclusive_boundaries(first, lo, hi) -> None:
    """Feature: extend-filter, Property 14: Date range matching follows the overlap rule over Date_Bounds

    Independent check for exact Gregorian days: inside iff lo <= day <= hi.

    **Validates: Requirements 12.2, 12.3, 12.4, 12.5, 12.7, 12.8, 12.9, 12.10, 12.14, 12.15**
    """
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    dv = DateValue(value=first.isoformat(), precision="day")
    cond = EventCondition(
        date_from=lo.isoformat() if lo else None, date_to=hi.isoformat() if hi else None
    )
    expected = (lo is None or lo <= first) and (hi is None or first <= hi)
    assert (_run([_event(0, date=dv)], [cond]) == {"p0"}) == expected


# ---------------------------------------------------------------------------
# Property 15: place option
# ---------------------------------------------------------------------------


@st.composite
def _place_worlds(draw):
    n = draw(st.integers(1, 7))
    parents = [draw(st.one_of(st.none(), st.integers(0, i - 1))) if i else None for i in range(n)]
    places = [
        Place(id=f"pl{i}", type="ort", name=f"N{i}",
              parent_place_id=None if parents[i] is None else f"pl{parents[i]}")
        for i in range(n)
    ]
    ids = [f"pl{i}" for i in range(n)]
    event_places = draw(
        st.lists(st.one_of(st.none(), st.sampled_from(ids + ["dangling"])), min_size=1, max_size=8)
    )
    selected = draw(st.sampled_from(ids))
    option = draw(st.sampled_from(["empty", "has", "missing", "specific"]))
    return places, parents, event_places, selected, option


@settings(max_examples=200, deadline=None)
@given(world=_place_worlds())
def test_property_15_place_option(world) -> None:
    """Feature: extend-filter, Property 15: Event place option matches Empty/Has/Missing/Specific consistently with descendants

    **Validates: Requirements 13.3, 13.4, 13.5, 13.6, 13.7, 13.8, 13.11**
    """
    places, parents, event_places, selected, option = world
    events = [
        _event(i, place=None if pid is None else PlaceRef(place_id=pid))
        for i, pid in enumerate(event_places)
    ]
    cond = EventCondition(place_option=option, place_id=selected if option == "specific" else None)

    def under(pid: str) -> bool:  # naive: walk up the parent chain
        seen = set()
        cur = int(pid[2:]) if pid.startswith("pl") else None
        while cur is not None and cur not in seen:
            if f"pl{cur}" == selected:
                return True
            seen.add(cur)
            cur = parents[cur]
        return False

    def ok(pid) -> bool:
        if option == "empty":
            return True
        if option == "has":
            return pid is not None
        if option == "missing":
            return pid is None
        return pid is not None and pid != "dangling" and under(pid)

    expected = {f"p{i}" for i, pid in enumerate(event_places) if ok(pid)}
    assert _run(events, [cond], places) == expected


# ---------------------------------------------------------------------------
# Property 16: source option
# ---------------------------------------------------------------------------


def _refs(draw, tag):
    n = draw(st.integers(0, 2))
    return [SourceRef(source_id=draw(st.sampled_from(["s1", "s2", "nonexistent"])),
                      quality="primary", note=tag) for _ in range(n)]


@st.composite
def _cited_events(draw):
    out = []
    for i in range(draw(st.integers(1, 6))):
        dv = None
        if draw(st.booleans()):
            dv = DateValue(value="1850", precision="year", source_refs=_refs(draw, "d"))
        place = None
        if draw(st.booleans()):
            place = PlaceRef(place_id="x", source_refs=_refs(draw, "p"))
        from_place = None
        if draw(st.booleans()):
            from_place = PlaceRef(place_id="y", source_refs=_refs(draw, "f"))
        out.append(_event(i, "flytt", date=dv, place=place, from_place=from_place,
                          source_refs=_refs(draw, "e")))
    return out


@settings(max_examples=200, deadline=None)
@given(events=_cited_events(), option=st.sampled_from(["all", "has", "missing"]))
def test_property_16_source_option_matches_event_citations(events, option) -> None:
    """Feature: extend-filter, Property 16: Event source option matches event_citations() across all four contexts

    **Validates: Requirements 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8**
    """
    def count(e: Event) -> int:  # naive: all four locations, whatever the source id
        total = len(e.source_refs)
        total += len(e.date.source_refs) if e.date else 0
        total += len(e.place.source_refs) if e.place else 0
        total += len(e.from_place.source_refs) if e.from_place else 0
        return total

    for e in events:
        assert count(e) == len(event_citations(e))
    result = _run(events, [EventCondition(source_option=option)])
    expected = {
        f"p{i}" for i, e in enumerate(events)
        if option == "all" or (option == "has") == (count(e) > 0)
    }
    assert result == expected


# ---------------------------------------------------------------------------
# Property 17: cause of death on the same death event
# ---------------------------------------------------------------------------

_CAUSES = st.one_of(
    st.none(), st.just(""), st.just("   "),
    st.sampled_from(["Lungsot", " lungsot ", "Slaganfall", "Ålderdom", "LUNGSOT och feber"]),
)


@st.composite
def _death_worlds(draw):
    events = []
    for i in range(draw(st.integers(1, 6))):
        etype = draw(st.sampled_from(["death", "death", "birth"]))
        dv = draw(st.one_of(st.none(), st.sampled_from([1840, 1850, 1860]).map(
            lambda y: DateValue(value=str(y), precision="year"))))
        events.append(_event(i, etype, person="P", date=dv, cause_of_death=draw(_CAUSES)))
    option = draw(st.sampled_from(["all", "has", "missing", "specific"]))
    needle = draw(st.sampled_from(["", "  ", "lungsot", " LUNG ", "xyz"]))
    return events, option, needle, draw(st.sampled_from([None, "1850", "1860"]))


@settings(max_examples=200, deadline=None)
@given(world=_death_worlds())
def test_property_17_cause_of_death_on_same_death_event(world) -> None:
    """Feature: extend-filter, Property 17: Cause of death is evaluated on the same death event as the rest of the condition

    **Validates: Requirements 15.4, 15.5, 15.6, 15.7, 15.9, 15.10**
    """
    events, option, needle, year = world
    cond = EventCondition(
        event_type="death", date_from=year, date_to=year,
        cause_of_death_option=option, cause_of_death_text=needle,
    )

    def cause_ok(e: Event) -> bool:
        cause = (e.cause_of_death or "").strip()
        if option == "has":
            return cause != ""
        if option == "missing":
            return cause == ""
        if option == "specific":
            n = needle.strip()
            return n == "" or n.lower() in cause.lower()
        return True

    def date_ok(e: Event) -> bool:
        return year is None or (e.date is not None and e.date.value == year)

    expected = any(e.type == "death" and date_ok(e) and cause_ok(e) for e in events)
    assert (_run(events, [cond]) == {"P"}) == expected
