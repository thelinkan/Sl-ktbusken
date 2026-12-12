"""Property test for birth_sort_key (family-view-child-order, Property 5)."""

from __future__ import annotations

from hypothesis import given, settings, strategies as st

from slaktbusken.model.date_semantics import date_bounds
from slaktbusken.model.event import DateValue, Event, Participant
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.ui.views.child_order import birth_sort_key

_QUALIFIERS = [
    "exact", "about", "estimated", "calculated", "before", "after", "from",
    "to", "interpreted", "between", "from_to", "unparsed",
]
_PRECISIONS = ["day", "month", "year", "approximate"]
_EVENT_TYPES = ["birth", "birth", "birth", "death", "marriage", "baptism"]
_PERSONS = ["p1", "p2", "p3"]

_iso = st.one_of(
    st.integers(1, 2100).map(lambda y: f"{y:04d}"),
    st.tuples(st.integers(1, 2100), st.integers(1, 12)).map(
        lambda t: f"{t[0]:04d}-{t[1]:02d}"
    ),
    st.dates().map(lambda d: d.isoformat()),
    st.just(""),
    st.just("garbage"),
)

_date_values = st.builds(
    DateValue,
    value=_iso,
    precision=st.sampled_from(_PRECISIONS),
    qualifier=st.sampled_from(_QUALIFIERS),
    value_to=st.one_of(st.none(), _iso),
    original_text=st.one_of(st.none(), st.just("text")),
)

_events = st.lists(
    st.tuples(
        st.sampled_from(_EVENT_TYPES),
        st.lists(st.sampled_from(_PERSONS), min_size=1, max_size=2, unique=True),
        st.one_of(st.none(), _date_values),
    ),
    max_size=8,
)


def _expected(events: list[Event], person_id: str):
    shown = None
    for event in events:
        if (
            event.type == "birth"
            and event.date
            and any(p.person_id == person_id for p in event.participants)
        ):
            shown = event.date
    if shown is None:
        return None
    earliest = date_bounds(shown).earliest
    return None if earliest is None else earliest.toordinal()


# Feature: family-view-child-order, Property 5: Birth sort key uses the earliest bound of the displayed birth event
# **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**
@settings(max_examples=100)
@given(specs=_events)
def test_birth_sort_key_uses_earliest_bound_of_displayed_birth(specs):
    events = [
        Event(
            id=f"e{i}",
            type=etype,
            participants=[Participant(person_id=p, role="subject") for p in people],
            date=dv,
        )
        for i, (etype, people, dv) in enumerate(specs)
    ]
    data = ProjectData(
        project=ProjectMetadata(title="T", main_person_id="p1"), events=events
    )
    for person_id in _PERSONS + ["missing"]:
        assert birth_sort_key(data, person_id) == _expected(events, person_id)
