"""Property test for family view child ordering (stability)."""

from hypothesis import given, settings, strategies as st

from slaktbusken.ui.views.child_order import order_children_by_birth


# Feature: family-view-child-order, Property 3: Ties and undated items keep stored order
@settings(max_examples=100)
@given(
    keys=st.lists(
        st.one_of(st.none(), st.integers(min_value=1, max_value=5)),
        max_size=30,
    )
)
def test_ties_and_undated_keep_stored_order(keys):
    """**Validates: Requirements 1.3, 1.4, 2.2, 2.3**"""
    items = list(enumerate(keys))  # (stored index, key); index makes items unique
    result = order_children_by_birth(items, lambda item: item[1])

    assert sorted(result) == sorted(items)
    for k in set(keys):
        original = [i for i, key in items if key == k]
        in_result = [i for i, key in result if key == k]
        assert in_result == original
