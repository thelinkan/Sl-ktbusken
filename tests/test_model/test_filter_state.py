"""Tests for the Edited/Applied state pair (Requirement 6)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.filtering.filter_model import FilterModel
from slaktbusken.model.filtering.filter_state import FilterStatePair
from tests.test_model.filter_strategies import apply_mutation, filter_models, mutations

_ACTIONS = st.one_of(
    mutations.map(lambda m: ("edit", m)),
    st.just(("clear", None)),
    st.just(("ok", None)),
    st.just(("apply", None)),
    st.just(("cancel", None)),
)


def _shares_references(first: FilterModel, second: FilterModel) -> bool:
    if first is second:
        return True
    for name in ("general", "events_places", "relationships", "dna_clusters", "research"):
        if getattr(first, name) is getattr(second, name):
            return True
    first_conditions = first.events_places.conditions
    second_conditions = second.events_places.conditions
    if first_conditions is second_conditions:
        return True
    if any(a is b for a in first_conditions for b in second_conditions):
        return True
    return (
        first.relationships.ancestor_filter is second.relationships.ancestor_filter
        or first.relationships.descendant_filter is second.relationships.descendant_filter
    )


# Feature: extend-filter, Property 8: Edited/Applied separation across OK, Apply and Cancel
# **Validates: Requirements 6.1, 6.3, 6.4, 6.5, 6.7, 6.9**
@settings(max_examples=200, deadline=None)
@given(initial=filter_models(), actions=st.lists(_ACTIONS, max_size=40))
def test_property_8_edited_applied_separation(
    initial: FilterModel, actions: list[tuple[str, object]]
) -> None:
    pair = FilterStatePair(initial)
    # Reference state machine: plain snapshots built independently of the pair.
    ref_edited = initial.clone()
    ref_applied = initial.clone()
    assert pair.applied == ref_applied
    assert pair.edited == ref_edited

    for kind, payload in actions:
        if kind == "edit":
            apply_mutation(pair.edited, payload)  # type: ignore[arg-type]
            apply_mutation(ref_edited, payload)  # type: ignore[arg-type]
        elif kind == "clear":
            pair.edited.reset_all()
            ref_edited.reset_all()
        elif kind in ("ok", "apply"):
            getattr(pair, kind)()
            ref_applied = ref_edited.clone()
        else:
            pair.cancel()
            ref_edited = ref_applied.clone()
            # After cancel Edited equals Applied; discarded edits never reached Applied.
            assert pair.edited == pair.applied

        assert pair.applied == ref_applied
        assert pair.edited == ref_edited
        assert not _shares_references(pair.edited, pair.applied)


def test_cancel_after_apply_keeps_applied_value_a_b_c() -> None:
    pair = FilterStatePair()
    pair.edited.general.given = "A"
    pair.apply()
    assert pair.applied.general.given == "A"

    pair.edited.general.given = "B"
    pair.apply()
    assert pair.applied.general.given == "B"

    pair.edited.general.given = "C"
    assert pair.applied.general.given == "B"
    pair.cancel()
    assert pair.edited.general.given == "B"
    assert pair.applied.general.given == "B"


def test_clear_all_does_not_change_applied_until_applied() -> None:
    pair = FilterStatePair()
    pair.edited.general.surname = "Svensson"
    pair.edited.events_places.add_condition()
    pair.ok()

    pair.edited.reset_all()
    assert pair.edited == FilterModel()
    assert pair.applied.general.surname == "Svensson"
    assert len(pair.applied.events_places.conditions) == 1

    pair.apply()
    assert pair.applied == FilterModel()


def test_edits_after_apply_do_not_leak_into_applied() -> None:
    pair = FilterStatePair()
    pair.edited.events_places.add_condition()
    pair.apply()
    pair.edited.events_places.conditions[0].event_type = "BIRT"
    pair.edited.events_places.add_condition()
    assert len(pair.applied.events_places.conditions) == 1
    assert pair.applied.events_places.conditions[0].event_type != "BIRT"
