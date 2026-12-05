# Design Document: Family View Child Order

## Overview

The family view draws children in the stored order of `Family.children`. This design adds one pure, Qt-free function, `order_children_by_birth`, and calls it at the two places in `FamilyView.render` where child lists are built. The function sorts by the earliest day of each child's displayed birth event. Undated children follow the dated ones in their original order. The selected person is handled by the caller, which puts the selected person first and sorts only the siblings. Nothing is written back to project data.

## Analysis of the current ordering code

`slaktbusken/ui/views/family_view.py`, `FamilyView.render`:

- **Sibling row.** `siblings = [cid for cid in sibling_source.children if cid != active_person_id]`, then `all_sibling_ids = [active_person_id] + siblings`. The selected person is already first. The siblings keep stored order. Boxes are placed left to right by index in `sibling_boxes`, and the sibling bar and drops use the same index, so reordering `siblings` before STEP 1 reorders everything consistently.
- **Children under a partner (STEP 4).** For each partner group, `merged_children` is built from `fam.children` of each family in `group_families`, filtered to links from `box.person_id`. Stored order is kept, grouped by family. The child boxes are then stacked at `cur_y`, followed by the "Lägg till barn" placeholder at the next `cur_y`. The "Lägg till partner" placeholder is placed after the last group. Because these positions come from `cur_y`, sorting `merged_children` before the loop keeps the placeholders in place automatically.
- **Birth date displayed.** `_build_display_data` loops over `person_box_events(...)` (project order, birth/death/marriage only) and overwrites `birth_date` for each birth event that has a date. The displayed value is therefore the last birth event with a date. The sort key must use the same event.
- **Lookup cost.** `person_box_events` uses the render-scoped `DiagramLookup` index (`events_by_person`), so each call is a dictionary lookup during a render.
- **Date helpers.** `slaktbusken/model/date_semantics.py` provides `date_bounds(dv)` (earliest/latest day, `known` flag) and `sort_key(dv)`. `sort_key` orders unknown dates last and treats open starts as earliest, so it does not fit the "before 1900 is undated" rule. The design uses `date_bounds(dv).earliest` directly.
- **Other views.** The ancestry and descendants views, person list, reports and GEDCOM export do not use this code path for ordering, and they are not changed.

## Architecture

```mermaid
flowchart LR
    R[FamilyView.render] -->|siblings ids| S[order_children_by_birth]
    R -->|merged_children per partner group| S
    S --> K[birth_sort_key via person_box_events and date_bounds]
    K --> L[DiagramLookup index]
```

The new module is `slaktbusken/ui/views/child_order.py`, next to `parent_display.py`. It imports only model and service code, so tests need no `QApplication`.

## Components and Interfaces

```python
# slaktbusken/ui/views/child_order.py
from __future__ import annotations
from typing import Callable, Optional, Sequence, TypeVar
from slaktbusken.model.date_semantics import date_bounds
from slaktbusken.services.diagram_lookup import person_box_events

T = TypeVar("T")


def birth_sort_key(project_data, person_id: str) -> Optional[int]:
    """Earliest day (date ordinal) of the displayed birth event, or None."""
    shown = None
    for event in person_box_events(project_data, person_id):
        if event.type == "birth" and event.date:
            shown = event          # last dated birth event wins, as in the box
    if shown is None:
        return None
    earliest = date_bounds(shown.date).earliest
    return None if earliest is None else earliest.toordinal()


def order_children_by_birth(
    items: Sequence[T],
    key_of: Callable[[T], Optional[int]],
) -> list[T]:
    """Return items ascending by key; None keys last; ties keep input order."""
    keyed = [(key_of(item), item) for item in items]      # one lookup per item
    dated = sorted(
        (kv for kv in keyed if kv[0] is not None), key=lambda kv: kv[0]
    )                                                      # sorted() is stable
    undated = [kv for kv in keyed if kv[0] is None]
    return [item for _, item in dated] + [item for _, item in undated]
```

Call sites in `FamilyView.render`:

1. Siblings: `siblings = order_children_by_birth(siblings, lambda cid: birth_sort_key(project_data, cid))`, applied before `all_sibling_ids = [active_person_id] + siblings`. The selected person is never in the sorted list, so the selected person stays first.
2. Children per partner group: after `merged_children` is built, `merged_children = order_children_by_birth(merged_children, lambda pair: birth_sort_key(project_data, pair[0]))`. The sort covers all families of the group, so merged biological and foster children form one stack.

The generic `key_of` parameter lets the same function sort plain ids and `(child_id, Family)` pairs.

## Data Models

No new data models and no persistence changes. The sort key is a plain `int` (proleptic Gregorian ordinal) or `None`.

## Error Handling

- A missing person or a person with no birth event yields `None` and sorts last.
- `date_bounds` returns an unknown result for unparsed or invalid dates, so no exception reaches the renderer. The earliest bound is then `None`.
- A child id that does not resolve to a person is already skipped by the existing `_find_person` check. The sorter only returns ids and never filters them.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Ordering is a permutation that leaves the input unchanged

For any list of items and any key function, `order_children_by_birth` returns a new list with the same multiset of items, and the input list is equal to its copy taken before the call.

**Validates: Requirements 4.2, 4.3**

### Property 2: Dated items ascend and precede undated items

For any list of items with keys that are integers or `None`, in the result all items with an integer key appear before all items with a `None` key, and the integer keys are non-decreasing.

**Validates: Requirements 1.2, 1.3, 2.1, 2.2**

### Property 3: Ties and undated items keep stored order

For any list of items, items with equal keys (including all `None` keys) appear in the result in the same relative order as in the input.

**Validates: Requirements 1.3, 1.4, 2.2, 2.3**

### Property 4: The selected person stays first

For any selected person, any set of siblings and any birth dates (earlier or later than the selected person's), the sibling row id list built by the family view starts with the selected person.

**Validates: Requirements 1.1, 1.5**

### Property 5: Birth sort key uses the earliest bound of the displayed birth event

For any person with any number of birth events with generated dates, `birth_sort_key` equals the ordinal of `date_bounds(d).earliest` where `d` is the date of the last birth event that has a date, and is `None` when there is no such event or the earliest bound is open or unknown.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

### Property 6: Family data is not modified by rendering

For any project, rendering the family view leaves every `Family.children` list equal to its value before the render.

**Validates: Requirements 4.1**

## Testing Strategy

**Unit tests (`tests/test_ui/test_child_order.py`, no Qt):**
- `birth_sort_key`: no birth event, undated birth event, exact date, range, `about`, `before` (open start), unparsed text, several birth events (last dated wins, a later event without date is ignored).
- `order_children_by_birth`: the user's example (Göte 1910, Greta 1914 with the selected person excluded), undated last, ties stable, empty list, single item.

**Property tests (Hypothesis, already a dev dependency, `max_examples=100`):** Properties 1, 2, 3 and 5 over generated keys and `DateValue`s. Tag format: `# Feature: family-view-child-order, Property N: <text>`.

**GUI/layout tests (extend `tests/test_ui/test_family_view.py`, using its `_render` helper and `QGraphicsScene`):**
- Sibling row: with the selected person born 1912 and siblings born 1914 and 1910, person boxes in the sibling row sorted by x position are selected, 1910, 1914 (Property 4).
- Selected person born after all siblings is still leftmost.
- Child stack under one partner: children born 1955 and 1954 appear top to bottom as 1954, 1955.
- Two partners: each partner's children are sorted separately and the partner order is unchanged.
- Merged biological and foster family with the same partner: one sorted stack.
- Placeholders: the "Lägg till barn" placeholder y is greater than the y of the last child in its block, and the "Lägg till partner" placeholder is below the last block (placeholders keep position).
- Undated children come after dated ones in both the row and the stack.
- `Family.children` is unchanged after render (Property 6).

Hypothesis is used for the pure sorter and key only. Layout and rendering are covered with example-based tests.
