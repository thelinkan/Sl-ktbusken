# Implementation Plan: Family View Child Order

## Overview

Add a Qt-free sorter module, then call it from the two places in `FamilyView.render` that build child lists (the sibling row and the per-partner child stacks). Each step is tested right after it is written. All tasks are required.

## Tasks

- [x] 1. Create the child-order sorter
  - [x] 1.1 Create `slaktbusken/ui/views/child_order.py` with `birth_sort_key` and `order_children_by_birth`
    - `birth_sort_key(project_data, person_id)` uses `person_box_events`, takes the last birth event that has a date, and returns the ordinal of `date_bounds(date).earliest`, or `None`
    - `order_children_by_birth(items, key_of)` computes each key once, sorts dated items with a stable sort, appends undated items in input order, and returns a new list
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 4.2, 4.3, 5.1, 5.2_

  - [x] 1.2 Write unit tests in `tests/test_ui/test_child_order.py`
    - `birth_sort_key`: no birth event, birth event without date, exact date, range, `about`, `before` (open start gives `None`), unparsed text, several birth events (last dated wins; a later event without date is ignored)
    - `order_children_by_birth`: Göte 1910 before Greta 1914, undated last, ties stable, empty list, single item, input list not modified
    - Call counting: `key_of` is called exactly once per item
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 4.2, 4.3, 5.1_

  - [x] 1.3 Write property test for permutation and input immutability
    - **Property 1: Ordering is a permutation that leaves the input unchanged**
    - **Validates: Requirements 4.2, 4.3**

  - [x] 1.4 Write property test for dated-before-undated ascending order
    - **Property 2: Dated items ascend and precede undated items**
    - **Validates: Requirements 1.2, 1.3, 2.1, 2.2**

  - [x] 1.5 Write property test for stable ties
    - **Property 3: Ties and undated items keep stored order**
    - **Validates: Requirements 1.3, 1.4, 2.2, 2.3**

  - [x] 1.6 Write property test for the birth sort key
    - **Property 5: Birth sort key uses the earliest bound of the displayed birth event**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

- [x] 2. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Apply the ordering in the family view
  - [x] 3.1 Sort the sibling row in `FamilyView.render`
    - Sort `siblings` (the selected person excluded) with `order_children_by_birth` before `all_sibling_ids = [active_person_id] + siblings`
    - Do not change `Family.children`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 4.1, 4.4_

  - [x] 3.2 Sort the child stack of each partner group in `FamilyView.render`
    - Sort `merged_children` (a list of `(child_id, Family)` pairs) after it is built and before the child boxes are placed, keyed on the child id
    - Leave the placeholder code unchanged so that "Lägg till barn" and "Lägg till partner" keep following `cur_y`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 4.1, 4.4_

  - [x] 3.3 Write layout tests for the sibling row in `tests/test_ui/test_family_view.py`
    - Selected person 1912 with siblings 1914 and 1910: boxes sorted by x are selected, 1910, 1914
    - Selected person born after all siblings is still leftmost
    - Undated siblings come after dated siblings in stored order
    - Property 4 as an example-based test over several date combinations
    - **Property 4: The selected person stays first**
    - **Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5**

  - [x] 3.4 Write layout tests for the child stacks in `tests/test_ui/test_family_view.py`
    - One partner with children born 1955 and 1954 stored in the order 1955, 1954: y positions give 1954 above 1955
    - Two partners: each stack sorted separately and the partner order unchanged
    - Biological and foster family with the same partner: one sorted stack
    - Undated children below dated children
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [x] 3.5 Write regression tests for placeholder positions and data immutability in `tests/test_ui/test_family_view.py`
    - "Lägg till barn" is below the last child of its block, and the owning `family_id` is unchanged
    - "Lägg till partner" is below the last partner block of the selected person
    - Every `Family.children` list equals its pre-render value after `render`
    - **Property 6: Family data is not modified by rendering**
    - **Validates: Requirements 2.6, 2.7, 4.1**

- [x] 4. Final checkpoint - Ensure all tests pass
  - Run `tests/test_ui/test_family_view.py`, `tests/test_ui/test_child_order.py` and the rest of the suite. Ensure all tests pass, ask the user if questions arise.

## Notes

- All tasks are required, including the tests.
- Property tests use Hypothesis with `max_examples=100` and carry the tag `# Feature: family-view-child-order, Property N: <text>`.
- Only the family view layer changes. Person list, reports, GEDCOM export and the other diagram views are untouched.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "1.4", "1.5", "1.6", "3.1"] },
    { "id": 2, "tasks": ["3.2"] },
    { "id": 3, "tasks": ["3.3", "3.4", "3.5"] }
  ]
}
```
