"""Property tests for resetting, clearing all and the Event_Condition cap.

Feature: extend-filter
"""

from __future__ import annotations

import copy

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.filtering.event_condition import (
    MAXIMUM_EVENT_CONDITIONS,
    EventCondition,
)
from slaktbusken.model.filtering.filter_model import (
    EventsPlacesSettings,
    FilterModel,
)
from tests.test_model.filter_strategies import filter_models

_CONDITION_PREFIX = "events_places.condition."

# Active_Condition key -> (path to owner object, {attribute: neutral value}).
_OWNED_FIELDS: dict[str, tuple[str, dict[str, object]]] = {
    "general.given": ("general", {"given": ""}),
    "general.surname": ("general", {"surname": ""}),
    "general.birth_surname": ("general", {"birth_surname": ""}),
    "general.gender": ("general", {"gender": "all"}),
    "general.title": ("general", {"title": ""}),
    "general.occupation": ("general", {"occupation": ""}),
    "general.notes": ("general", {"notes": ""}),
    "events_places.place": ("events_places", {"place_id": None}),
    "events_places.source": ("events_places", {"source_id": None}),
    "relationships.biological_parents": ("relationships", {"biological_parents": "all"}),
    "relationships.children": ("relationships", {"children": "all"}),
    "relationships.partners": ("relationships", {"partners": "all"}),
    "relationships.siblings": ("relationships", {"siblings": "all"}),
    "relationships.ancestor": (
        "relationships.ancestor_filter",
        {"person_id": None, "include_adoptive": False, "include_foster": False},
    ),
    "relationships.descendant": (
        "relationships.descendant_filter",
        {"person_id": None, "include_adoptive": False, "include_foster": False},
    ),
    "dna_clusters.profile": ("dna_clusters", {"profile_existence": "all"}),
    "dna_clusters.match": ("dna_clusters", {"dna_match_person_id": None}),
    "dna_clusters.cluster": ("dna_clusters", {"cluster_name": ""}),
    "research.cases": ("research", {"cases": "all"}),
    "research.status": ("research", {"status": "all"}),
    "research.actions": ("research", {"actions": "all"}),
}


def _resolve(model: FilterModel, path: str) -> object:
    target: object = model
    for part in path.split("."):
        target = getattr(target, part)
    return target


@st.composite
def _model_and_index(draw: st.DrawFn) -> tuple[FilterModel, int]:
    """A model with at least one Active_Condition and an index into it."""
    model = draw(filter_models().filter(lambda m: m.total_count() > 0))
    return model, draw(st.integers(0, model.total_count() - 1))


# Feature: extend-filter, Property 3: Resetting one Active_Condition changes only that condition
# **Validates: Requirements 1.3, 5.5, 5.6, 5.7**
@settings(max_examples=200, deadline=None)
@given(data=_model_and_index())
def test_reset_changes_only_that_condition(data: tuple[FilterModel, int]) -> None:
    model, index = data
    original = copy.deepcopy(model)
    condition = model.active_conditions()[index]

    condition.reset()

    expected = copy.deepcopy(original)
    if condition.key.startswith(_CONDITION_PREFIX):
        entry = int(condition.key[len(_CONDITION_PREFIX):])
        del expected.events_places.conditions[entry]
        # Exactly that entry is gone; the others are unchanged and in order.
        assert len(model.events_places.conditions) == len(original.events_places.conditions) - 1
        assert model.events_places.conditions == (
            original.events_places.conditions[:entry]
            + original.events_places.conditions[entry + 1 :]
        )
    else:
        path, neutral = _OWNED_FIELDS[condition.key]
        owner = _resolve(expected, path)
        for name, value in neutral.items():
            setattr(owner, name, value)
            assert getattr(_resolve(model, path), name) == value

    assert model == expected


# Feature: extend-filter, Property 4: Clearing all conditions returns to the Neutral_State
# **Validates: Requirements 4.12, 5.8**
@settings(max_examples=200, deadline=None)
@given(model=filter_models())
def test_reset_all_returns_to_neutral_state(model: FilterModel) -> None:
    model.reset_all()

    assert model.total_count() == 0
    assert model.active_conditions() == []
    assert model.events_places.conditions == []
    assert model == FilterModel()


# Feature: extend-filter, Property 5: Event_Condition list never exceeds the maximum, and a rejected add changes nothing
# **Validates: Requirements 10.1, 10.2**
@settings(max_examples=100, deadline=None)
@given(extra=st.integers(1, 5))
def test_condition_cap_and_rejected_add_changes_nothing(extra: int) -> None:
    section = EventsPlacesSettings()

    for expected_length in range(1, MAXIMUM_EVENT_CONDITIONS + 1):
        assert section.add_condition() is True
        assert len(section.conditions) == expected_length

    for _ in range(extra):
        snapshot = copy.deepcopy(section.conditions)
        assert section.add_condition() is False
        assert len(section.conditions) == MAXIMUM_EVENT_CONDITIONS
        assert section.conditions == snapshot
        assert all(isinstance(c, EventCondition) for c in section.conditions)


# Feature: extend-filter, Property 5: Event_Condition list never exceeds the maximum, and a rejected add changes nothing
# **Validates: Requirements 10.1, 10.2**
@settings(max_examples=100, deadline=None)
@given(model=filter_models())
def test_add_on_arbitrary_model_respects_cap(model: FilterModel) -> None:
    section = model.events_places
    before = copy.deepcopy(section.conditions)

    accepted = section.add_condition()

    if len(before) >= MAXIMUM_EVENT_CONDITIONS:
        assert accepted is False
        assert section.conditions == before
    else:
        assert accepted is True
        assert section.conditions[:-1] == before
        assert len(section.conditions) == len(before) + 1
    assert len(section.conditions) <= MAXIMUM_EVENT_CONDITIONS
