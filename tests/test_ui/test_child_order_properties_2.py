"""Property test for order_children_by_birth: dated ascend, undated last."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.ui.views.child_order import order_children_by_birth

# Items are (unique id, key); key is a date ordinal or None (undated).
_keys = st.one_of(st.none(), st.integers(min_value=1, max_value=800_000))
_items = st.lists(_keys, max_size=30).map(lambda ks: list(enumerate(ks)))


# Feature: family-view-child-order, Property 2: Dated items ascend and precede undated items
@settings(max_examples=100)
@given(items=_items)
def test_dated_items_ascend_and_precede_undated(items):
    """**Validates: Requirements 1.2, 1.3, 2.1, 2.2**"""
    result = order_children_by_birth(items, lambda item: item[1])

    keys = [k for _, k in result]
    dated = [k for k in keys if k is not None]
    n_dated = len(dated)

    # Dated keys are non-decreasing.
    assert dated == sorted(dated)
    # Every dated item precedes every undated item.
    assert all(k is not None for k in keys[:n_dated])
    assert all(k is None for k in keys[n_dated:])
    # Nothing lost or duplicated.
    assert sorted(result) == sorted(items)
