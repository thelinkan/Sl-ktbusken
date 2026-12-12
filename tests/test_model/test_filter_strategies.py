"""Sanity checks for the shared filter strategies."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.filtering.event_condition import MAXIMUM_EVENT_CONDITIONS
from slaktbusken.model.filtering.filter_model import FilterModel, TABS

from tests.test_model.filter_strategies import (
    apply_mutations,
    event_condition_lists,
    event_conditions,
    filter_models,
    mutation_sequences,
)


@given(filter_models())
def test_generated_models_are_valid(model: FilterModel) -> None:
    assert isinstance(model, FilterModel)
    assert len(model.events_places.conditions) <= MAXIMUM_EVENT_CONDITIONS
    conditions = model.active_conditions()
    assert model.total_count() == len(conditions)
    assert sum(model.tab_count(t) for t in TABS) == len(conditions)
    for condition in conditions:
        assert condition.description


@given(event_conditions())
def test_generated_event_conditions_describe(condition) -> None:
    assert condition.description()


@settings(max_examples=200)
@given(event_condition_lists())
def test_event_condition_lists_within_capacity(items) -> None:
    assert len(items) <= MAXIMUM_EVENT_CONDITIONS


@given(st.data())
def test_at_capacity_lists_are_reachable(data) -> None:
    full = data.draw(
        st.lists(event_conditions(), min_size=MAXIMUM_EVENT_CONDITIONS, max_size=MAXIMUM_EVENT_CONDITIONS)
    )
    assert len(full) == MAXIMUM_EVENT_CONDITIONS


@given(filter_models(), mutation_sequences)
def test_mutations_keep_model_valid(model: FilterModel, steps) -> None:
    apply_mutations(model, steps)
    assert len(model.events_places.conditions) <= MAXIMUM_EVENT_CONDITIONS
    assert model.total_count() == len(model.active_conditions())
    model.reset_all()
    assert model.total_count() == 0
