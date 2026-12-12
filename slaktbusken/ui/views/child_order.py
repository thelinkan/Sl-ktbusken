"""Birth-date ordering of children for the family view (Qt-free)."""

from __future__ import annotations

from typing import Any, Callable, Optional, Sequence, TypeVar

from slaktbusken.model.date_semantics import date_bounds
from slaktbusken.services.diagram_lookup import person_box_events

T = TypeVar("T")


def birth_sort_key(project_data: Any, person_id: str) -> Optional[int]:
    """Earliest day (date ordinal) of the displayed birth event, or None.

    The displayed birth event is the last birth event, in project order,
    that has a date (the same one the person box shows). None is returned
    when there is no such event or its date has no earliest bound.
    """
    shown = None
    for event in person_box_events(project_data, person_id):
        if event.type == "birth" and event.date:
            shown = event
    if shown is None:
        return None
    earliest = date_bounds(shown.date).earliest
    return None if earliest is None else earliest.toordinal()


def order_children_by_birth(
    items: Sequence[T],
    key_of: Callable[[T], Optional[int]],
) -> list[T]:
    """Return a new list ascending by key; None keys last; ties keep input order."""
    keyed = [(key_of(item), item) for item in items]
    dated = sorted((kv for kv in keyed if kv[0] is not None), key=lambda kv: kv[0])
    undated = [kv for kv in keyed if kv[0] is None]
    return [item for _, item in dated] + [item for _, item in undated]
