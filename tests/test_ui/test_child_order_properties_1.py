"""Property test for order_children_by_birth: permutation, input unchanged."""

from collections import Counter

from hypothesis import given, settings, strategies as st

from slaktbusken.ui.views.child_order import order_children_by_birth

# Feature: family-view-child-order, Property 1: Ordering is a permutation that leaves the input unchanged


@settings(max_examples=100)
@given(
    items=st.lists(st.integers(min_value=0, max_value=20), max_size=30),
    keys=st.dictionaries(
        st.integers(min_value=0, max_value=20),
        st.one_of(st.none(), st.integers(min_value=-1000, max_value=1000)),
    ),
)
def test_ordering_is_permutation_and_input_unchanged(items, keys):
    """**Validates: Requirements 4.2, 4.3**"""
    before = list(items)

    result = order_children_by_birth(items, lambda item: keys.get(item))

    assert result is not items
    assert Counter(result) == Counter(before)
    assert len(result) == len(before)
    assert items == before
