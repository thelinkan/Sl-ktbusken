"""Pure (Qt-free) save and restore of the Filter_Dialog splitter width split.

The split is stored in ``AppSettings.filter_dialog_state`` as
``{"splitter_sizes": [tab_content_width, sidebar_width]}``. Restoring never
raises: a missing, non-numeric or too narrow value gives the default split.
"""

from __future__ import annotations

from typing import Optional

SPLITTER_SIZES_KEY = "splitter_sizes"

#: Default width split: (tab content, Sidebar), in pixels.
DEFAULT_SPLITTER_SIZES: tuple[int, int] = (460, 180)

#: Minimum width of each pane, in pixels.
MIN_TAB_PANE_WIDTH = 300
MIN_SIDEBAR_WIDTH = 120

#: Upper bound that rejects absurd stored values.
MAX_PANE_WIDTH = 100_000


def save_splitter_sizes(sizes: object) -> dict:
    """Return the state entry for ``sizes``, or an empty dict if invalid."""
    pair = _as_int_pair(sizes)
    if pair is None:
        return {}
    return {SPLITTER_SIZES_KEY: [pair[0], pair[1]]}


def restore_splitter_sizes(
    state: object,
    min_tab_width: int = MIN_TAB_PANE_WIDTH,
    min_sidebar_width: int = MIN_SIDEBAR_WIDTH,
) -> tuple[int, int]:
    """Return the stored width split, or the default split if unusable."""
    if not isinstance(state, dict):
        return DEFAULT_SPLITTER_SIZES
    pair = _as_int_pair(state.get(SPLITTER_SIZES_KEY))
    if pair is None:
        return DEFAULT_SPLITTER_SIZES
    left, right = pair
    if left < min_tab_width or right < min_sidebar_width:
        return DEFAULT_SPLITTER_SIZES
    return pair


def _as_int_pair(value: object) -> Optional[tuple[int, int]]:
    """Return ``value`` as two ints in range, or None if it is not one."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    result: list[int] = []
    for item in value:
        # bool is an int subclass but is not a width; floats are not accepted
        # so that a round trip returns exactly what was stored.
        if isinstance(item, bool) or not isinstance(item, int):
            return None
        if item < 0 or item > MAX_PANE_WIDTH:
            return None
        result.append(item)
    return result[0], result[1]
