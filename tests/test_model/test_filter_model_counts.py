"""Property tests for FilterModel counts (extend-filter, Properties 1 and 2)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.filtering.filter_model import TABS, FilterModel
from tests.test_model.filter_strategies import (
    _FIELD_TARGETS,
    apply_mutations,
    filter_models,
    mutation_sequences,
)

_SETTINGS = settings(max_examples=100, deadline=None)


@st.composite
def _active_single_field(draw):
    """(tab attribute, field name, active value) with the value away from neutral."""
    tab, name, _neutral, active = draw(st.sampled_from(_FIELD_TARGETS))
    return tab, name, draw(active)


@st.composite
def _single_active_setting(draw):
    """A step that moves exactly one setting away from neutral: (tab, apply function)."""
    kind = draw(st.sampled_from(["field", "ancestor", "descendant", "condition"]))
    if kind == "field":
        tab, name, value = draw(_active_single_field())
        return tab, lambda m: setattr(getattr(m, tab), name, value)
    if kind == "condition":
        return "events_places", lambda m: m.events_places.add_condition()
    person_id = draw(st.from_regex(r"I[0-9]{1,4}", fullmatch=True))
    attr = f"{kind}_filter"
    return "relationships", lambda m: setattr(getattr(m.relationships, attr), "person_id", person_id)


# Feature: extend-filter, Property 1: Neutral state has zero counts, active settings have nonzero counts
# **Validates: Requirements 1.2, 1.4, 1.5**
@_SETTINGS
@given(step=_single_active_setting())
def test_property_1_neutral_zero_and_active_nonzero(step):
    model = FilterModel()
    assert model.total_count() == 0
    assert model.active_conditions() == []
    for tab in TABS:
        assert model.tab_count(tab) == 0

    tab, apply = step
    apply(model)
    assert model.total_count() > 0
    assert any(c.tab == tab for c in model.active_conditions())
    assert model.tab_count(tab) > 0


# Feature: extend-filter, Property 1: Neutral state has zero counts, active settings have nonzero counts
# **Validates: Requirements 1.2, 1.4, 1.5**
@_SETTINGS
@given(model=filter_models())
def test_property_1_reset_all_returns_to_zero(model):
    model.reset_all()
    assert model.total_count() == 0
    assert model.active_conditions() == []


# Feature: extend-filter, Property 2: Total_Count is the sum of Tab_Counts
# **Validates: Requirements 1.4, 1.5**
@_SETTINGS
@given(steps=mutation_sequences)
def test_property_2_total_is_sum_of_tab_counts(steps):
    model = apply_mutations(FilterModel(), steps)
    conditions = model.active_conditions()
    assert model.total_count() == len(conditions)
    assert model.total_count() == sum(model.tab_count(t) for t in TABS)
    for tab in TABS:
        assert model.tab_count(tab) == len([c for c in conditions if c.tab == tab])
    assert all(c.tab in TABS for c in conditions)


# Feature: extend-filter, Property 2: Total_Count is the sum of Tab_Counts
# **Validates: Requirements 1.4, 1.5**
@_SETTINGS
@given(model=filter_models(), steps=mutation_sequences)
def test_property_2_holds_for_arbitrary_models(model, steps):
    apply_mutations(model, steps)
    assert model.total_count() == sum(model.tab_count(t) for t in TABS)
