# Requirements Document

## Introduction

In the family view (the family diagram), children are currently drawn in the stored order of `Family.children`. This feature orders them by date of birth, oldest first, in two places: the horizontal row of siblings under the parents, and the vertical stack of children under each partner of a person in that row. The selected person always stays in the leftmost column of the sibling row. Only the display order changes. Project data, the stored order of `Family.children`, and all other views stay as they are.

## Glossary

- **Family_View**: The family diagram renderer (`FamilyView` in `slaktbusken/ui/views/family_view.py`).
- **Selected_Person**: The active person that the Family_View is rendered for.
- **Sibling_Row**: The horizontal row of children of the drawn parent set, consisting of the Selected_Person and the siblings.
- **Partner_Block**: One spouse box, with the children of that partner set stacked beneath it, in the column under a person in the Sibling_Row. Families that share the same set of other partners form one Partner_Block.
- **Child_Stack**: The vertical list of child boxes inside one Partner_Block.
- **Birth_Event**: The birth event whose date the person box displays: the last birth event of the person, in project order, that has a date.
- **Birth_Sort_Key**: The earliest day that the date of the Birth_Event can denote (the earliest bound given by `date_bounds`). A person has no Birth_Sort_Key when there is no Birth_Event, or when the date has no earliest bound (unparsed, unusable, or open at the start such as "before 1900").
- **Dated_Child**: A child that has a Birth_Sort_Key.
- **Undated_Child**: A child that has no Birth_Sort_Key.
- **Child_Order_Sorter**: The Qt-free function that orders a list of person ids for display.
- **Placeholder_Boxes**: The "Lägg till barn" and "Lägg till partner" boxes in the Family_View.

## Requirements

### Requirement 1: Sibling row order

**User Story:** As a researcher, I want the siblings in the family view ordered by birth date, so that I can read the sibship in chronological order.

#### Acceptance Criteria

1. WHEN the Family_View renders the Sibling_Row, THE Family_View SHALL place the Selected_Person in the leftmost column.
2. WHEN the Family_View renders the Sibling_Row, THE Family_View SHALL place the siblings after the Selected_Person in ascending order of Birth_Sort_Key.
3. WHEN the Sibling_Row contains Undated_Child entries, THE Family_View SHALL place them after all Dated_Child entries, in their stored order in `Family.children`.
4. WHEN two siblings have equal Birth_Sort_Key values, THE Family_View SHALL keep them in their stored order in `Family.children`.
5. WHEN the Selected_Person is born after one of the siblings, THE Family_View SHALL still place the Selected_Person in the leftmost column.

### Requirement 2: Child stack order

**User Story:** As a researcher, I want the children under a partner in the family view ordered by birth date, so that I can see the oldest child first.

#### Acceptance Criteria

1. WHEN the Family_View renders a Child_Stack, THE Family_View SHALL stack the children from top to bottom in ascending order of Birth_Sort_Key.
2. WHEN a Child_Stack contains Undated_Child entries, THE Family_View SHALL place them below all Dated_Child entries, in their stored order.
3. WHEN two children in a Child_Stack have equal Birth_Sort_Key values, THE Family_View SHALL keep them in their stored order.
4. WHEN a person in the Sibling_Row has several Partner_Blocks, THE Family_View SHALL order the children of each Partner_Block independently of the other Partner_Blocks.
5. WHEN a Partner_Block merges the children of several families, THE Family_View SHALL order the merged children as one Child_Stack.
6. WHEN the Family_View renders a Partner_Block, THE Family_View SHALL place the "Lägg till barn" placeholder directly below the last child of that Partner_Block.
7. WHEN the Family_View renders the Selected_Person's column, THE Family_View SHALL place the "Lägg till partner" placeholder after the last Partner_Block.

### Requirement 3: Birth date comparison

**User Story:** As a researcher, I want birth dates compared the same way everywhere in the program, so that approximate and incomplete dates sort predictably.

#### Acceptance Criteria

1. THE Child_Order_Sorter SHALL derive the Birth_Sort_Key from the Birth_Event shown in the person box.
2. WHEN a Birth_Event date is a range or an approximate date, THE Child_Order_Sorter SHALL use the earliest day that the date can denote as the Birth_Sort_Key.
3. IF the date of the Birth_Event is unparsed or unusable, THEN THE Child_Order_Sorter SHALL treat the person as an Undated_Child.
4. IF the date of the Birth_Event has no earliest bound, THEN THE Child_Order_Sorter SHALL treat the person as an Undated_Child.
5. IF a person has no Birth_Event, THEN THE Child_Order_Sorter SHALL treat the person as an Undated_Child.
6. WHEN a person has several birth events, THE Child_Order_Sorter SHALL use the last birth event in project order that has a date.

### Requirement 4: Display-only ordering

**User Story:** As a researcher, I want only the display order to change, so that my data and other views stay untouched.

#### Acceptance Criteria

1. WHEN the Family_View renders, THE Family_View SHALL leave the order of `Family.children` unchanged.
2. WHEN the Child_Order_Sorter orders a list, THE Child_Order_Sorter SHALL return a new list that contains exactly the same person ids as the input list.
3. THE Child_Order_Sorter SHALL leave its input list unmodified.
4. THE Family_View SHALL apply the ordering in the family view layer only.

### Requirement 5: Ordering cost

**User Story:** As a researcher with large families, I want the ordering to add no noticeable cost, so that the diagram stays responsive.

#### Acceptance Criteria

1. WHEN the Child_Order_Sorter orders a list of n person ids, THE Child_Order_Sorter SHALL look up the Birth_Event of each person once.
2. WHEN the Child_Order_Sorter orders a list of n person ids, THE Child_Order_Sorter SHALL perform the comparison in O(n log n) time.
