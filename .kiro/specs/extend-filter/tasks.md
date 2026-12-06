# Implementation Plan: Extended Person List Filter (extend-filter)

## Overview

The feature is built bottom-up in the order the design layers it. First the Qt-free `FilterModel` package, then the evaluator parts (place hierarchy, relationship traversal, DNA match, date ranges, `EvaluationContext`) and the per-tab evaluators, then `AppSettings` persistence for the dialog state, then the reusable widgets, the five tab widgets, the Sidebar, the `FilterDialog`, the `PersonListPanel` integration, and finally removal of the old APIs with migration of the existing tests listed in the design. A performance test and a final checkpoint close the plan.

The old `ui/dialogs/filter_dialog.py` is moved into the new `filter_dialog/` package as a temporary legacy module (task 7.1) so the application keeps working until the new dialog replaces it in tasks 10 and 12. The old `FilterCriteria`/`filter_persons` APIs stay in place until task 13.5, so existing tests keep passing while the new code is added next to them.

Unit tests use `pytest`; property-based tests use Hypothesis (already a dev dependency), one test per design property, tagged `Feature: extend-filter, Property N: <title>` with at least 100 examples. Pure logic in `slaktbusken/model/filtering/` is tested without a `QApplication`. Qt widgets are tested with example-based GUI tests following the existing `tests/test_ui/` patterns. Internal identifiers and comments are English; every user-facing string is Swedish and comes from the design's label table.

## Tasks

- [x] 1. Qt-free filter model
  - [x] 1.1 Add the Swedish filter labels
    - Add the label entries of the design's "Table of final Swedish labels" that have no existing entry to `slaktbusken/ui/swedish_locale.py` (tab titles, option labels, sidebar texts, error messages, "(saknad person)", "(okänd plats)"), reusing existing `EVENT_TYPE_LABELS` and `SEX_LABELS`
    - Keep the model free of Qt: only the label constants are imported by the model, no widget code
    - Use the approved texts: Apply button "Verkställ", date messages "{villkor}: Från-datumet ligger efter till-datumet." and "{fält}: Datumet kunde inte läsas."
    - _Requirements: 24.1, 24.2, 24.3, 24.4, 24.5_
  - [x] 1.2 Create `slaktbusken/model/filtering/filter_model.py` with the per-tab settings and `FilterModel`
    - `ActiveCondition` (key, tab, description of at most 100 characters, reset closure over the owning settings object, focus hint)
    - `GeneralSettings`, `RelationshipSettings` with two `PersonRelationFilter`, `DnaClusterSettings`, `ResearchSettings`, each with `active_conditions()` and `reset()`; Neutral_State sentinels as in the design (`""`, `"all"`, `None`)
    - `FilterModel` with `tab_count`, `total_count`, `active_conditions`, `reset_all`, `clone` (deep copy); no cached counts; no Qt import
    - Placeholder `EventsPlacesSettings` holding only `place_id` until task 1.3 adds the condition list
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.9, 1.10, 7.5, 7.7, 8.1, 9.1, 16.1, 16.6, 17.3, 18.1, 18.4, 18.15, 19.1, 19.8, 19.9, 23.4_
  - [x] 1.3 Create `event_condition.py` and complete `EventsPlacesSettings`
    - `EventCondition` dataclass with the fields and defaults of the design
    - `EventsPlacesSettings.conditions`, `add_condition() -> bool` capped at `MAXIMUM_EVENT_CONDITIONS = 20`, `remove_condition(index)`, per-condition descriptions, reset closures that remove exactly one condition
    - Hidden sub-settings (cause of death for Missing/Multiple/All_Event_Types, date/place/source for Missing/Multiple) are ignored in `active_conditions()` and descriptions
    - _Requirements: 1.6, 1.7, 9.1, 10.1, 10.2, 10.13, 10.15, 15.11, 15.13_
  - [x] 1.4 Add the pure Edited/Applied state pair
    - Add `FilterStatePair` in `slaktbusken/model/filtering/filter_state.py` with `edited` and `applied` models and the methods `ok()`, `apply()`, `cancel()`; `FilterDialog` will delegate to it so the Edited/Applied rules are testable without Qt
    - `apply()`/`ok()` copy by `clone()`; `cancel()` replaces `edited` with a clone of `applied`
    - _Requirements: 6.1, 6.3, 6.4, 6.5, 6.7, 6.9_
  - [x] 1.5 Create shared Hypothesis strategies in `tests/test_model/filter_strategies.py`
    - Composites for `GeneralSettings`, `RelationshipSettings`, `DnaClusterSettings`, `ResearchSettings`, `EventCondition` (including at-capacity lists) and whole `FilterModel` values, with a mutation-sequence strategy (set field, add/remove condition)
    - _Requirements: 25.11_
  - [x] 1.6 Write property tests for counts and resets
    - **Property 1: Neutral state has zero counts, active settings have nonzero counts**
    - **Property 2: Total_Count is the sum of Tab_Counts**
    - **Validates: Requirements 1.2, 1.4, 1.5**
  - [x] 1.7 Write property tests for reset, clear all and the condition cap
    - **Property 3: Resetting one Active_Condition changes only that condition**
    - **Property 4: Clearing all conditions returns to the Neutral_State**
    - **Property 5: Event_Condition list never exceeds the maximum, and a rejected add changes nothing**
    - **Validates: Requirements 1.3, 1.6, 1.7, 4.12, 5.5, 5.6, 5.7, 5.8, 10.1, 10.2**
  - [x] 1.8 Write a property test for Edited/Applied separation
    - **Property 8: Edited/Applied separation across OK, Apply and Cancel**
    - **Validates: Requirements 6.1, 6.3, 6.4, 6.5, 6.7, 6.9**
  - [x] 1.9 Write unit tests for the model
    - Description length never above 100 characters; new Event_Condition is active immediately; `clone()` is independent of the original; removing one condition keeps the others; adding a setting keeps existing values (Requirement 1.10); the module imports no Qt (import-isolation test)
    - _Requirements: 1.10, 10.13, 23.4, 25.7_

- [x] 2. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Evaluator building blocks
  - [x] 3.1 Create `place_hierarchy.py` with `PlaceHierarchyIndex`
    - Parent-to-children map built once; `descendants(place_id)` includes the place itself, uses a visited set so a `parent_place_id` cycle terminates and each place is counted once; unknown id returns an empty set
    - _Requirements: 9.5, 9.9, 9.10, 9.11_
  - [x] 3.2 Create `relationship_traversal.py`
    - `traverse(graph, start, direction, parentage_types)` as a breadth-first search over `RelationshipGraph` edges from `graph_builder`, start-inclusive, visited-set cycle guard, biological only unless adoptive/foster are added
    - One-hop helpers for Biological_Parents (distinct persons, ignoring `parent_id = None` and non-biological types), Children (any parentage type), Partners and Siblings (shared parent of any type, excluding the person itself)
    - _Requirements: 16.2, 16.3, 16.4, 16.5, 16.7, 16.8, 16.9, 16.10, 16.12, 17.4, 17.5, 17.6, 17.7, 17.8, 17.9, 17.12, 17.13, 17.14_
  - [x] 3.3 Create `dna_match.py`
    - `dna_match_person_ids(person_id, profiles, matches)` returns the selected person plus every person sharing a `DnaMatch` with any of their profiles in either profile slot; leaves `get_dna_match_filtered_persons` in `cluster_filter.py` untouched
    - _Requirements: 18.6, 18.7, 18.8, 18.9, 18.11_
  - [x] 3.4 Create `date_range.py` for Event_Condition dates
    - Parse the from/to ISO text (year, year-month and full-date precision) into inclusive bounds using `date_semantics`; return distinct errors for unreadable text and for from later than to; equal from and to is valid
    - Overlap test of an event's `date_bounds()` against the filter span with open sides, an unknown or missing event date excluded whenever a bound is set
    - _Requirements: 12.2, 12.3, 12.4, 12.5, 12.7, 12.8, 12.9, 12.10, 12.11, 12.12, 12.14, 12.15_
  - [x] 3.5 Write unit tests for `PlaceHierarchyIndex` and traversal
    - Place cycle terminates; descendants at several depths; identical place names with different ids stay distinct; 3-generation ancestors and descendants; start person included; pedigree collapse and a circular relationship terminate; non-biological and `None` parent links ignored
    - _Requirements: 9.5, 9.9, 16.5, 17.12, 17.13, 25.2, 25.3_
  - [x] 3.6 Write unit tests for `dna_match` and `date_range`
    - Match recorded in either profile slot; several profiles; zero matches returns only the selected person; year/month precision expansion; open-ended ranges; inclusive boundaries; invalid range and unreadable date errors; each date representation (qualifiers, calendars)
    - _Requirements: 12.2, 12.3, 12.4, 12.5, 12.7, 12.8, 12.9, 12.10, 12.11, 12.12, 18.6, 18.7, 18.11, 25.2, 25.4_
  - [x] 3.7 Create `EvaluationContext` in `slaktbusken/model/filtering/evaluator.py`
    - Memoised lookups: `person_events` (participants plus events of the person's families, deduplicated by event id, built in one pass), `place_descendants`, `ancestors`, `descendants`, relationship one-hops, `dna_profile_ids`, `dna_match_persons`, `research_index`
    - Build the `RelationshipGraph` and `PlaceHierarchyIndex` once per context; unresolvable ids return empty sets instead of raising; never mutates `ProjectData`
    - _Requirements: 11.11, 22.5, 22.6, 23.1, 23.2, 23.8_
  - [x] 3.8 Write a property test for computation counts
    - **Property 23: Repeated references to the same place or relationship are computed once per evaluation**
    - **Validates: Requirements 22.5**

- [ ] 4. Per-tab evaluators
  - [x] 4.1 Create `general_eval.py`
    - Given names, Surname and Birth surname over Name records (trimmed, asterisk-stripped, case-insensitive substring, `birth` type only for Birth surname, independent records for Given names and Surname), gender with the Unknown fallback, Title, Occupation and Notes on the person fields only
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.6, 7.8, 7.9, 7.10, 7.11, 7.12, 8.2, 8.4, 8.5, 8.6, 8.7_
  - [x] 4.2 Write property tests for the General tab
    - **Property 9: General tab name and gender matching**
    - **Property 10: Title, Occupation and Notes are case-insensitive substrings on the person field only**
    - Add unit tests for empty and whitespace-only fields, each gender option, notes of the person only and AND combination of fields
    - **Validates: Requirements 7.2, 7.3, 7.4, 7.6, 7.8, 7.9, 7.10, 7.12, 8.2, 8.4, 8.5, 8.6, 8.7, 25.1**
  - [x] 4.3 Create `events_eval.py` with the Place_Filter and Event_Condition core
    - Place_Filter over `person_events` and the place descendants; Event_Condition type selection (including All_Event_Types), Has/Missing/Multiple counting with distinct event ids, same-event matching, independent AND across conditions
    - _Requirements: 9.5, 9.6, 9.7, 9.10, 10.14, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.10, 11.11_
  - [x] 4.4 Extend `events_eval.py` with the Event_Condition sub-criteria
    - Date overlap through `date_range`, place option Empty/Has/Missing/Specific (descendants, dangling ids), source option through `event_citations()` across all four contexts, cause of death on the same death event, hidden fields ignored per Condition_Type and event type
    - _Requirements: 12.2, 12.3, 12.4, 12.5, 12.7, 12.8, 12.9, 12.10, 12.14, 13.3, 13.4, 13.5, 13.6, 13.7, 13.8, 13.11, 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8, 15.4, 15.5, 15.6, 15.7, 15.9, 15.10, 15.11, 15.13_
  - [x] 4.5 Write property tests for Place_Filter and Event_Condition matching
    - **Property 11: Place_Filter matches the selected place and all its descendants, cycle-safe**
    - **Property 12: Event_Condition requirements are satisfied by one single event**
    - **Property 13: Several active Event_Conditions combine by AND, independently satisfiable**
    - **Validates: Requirements 9.5, 9.7, 9.9, 9.10, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.10, 11.11**
  - [x] 4.6 Write property tests for date, place, source and cause of death
    - **Property 14: Date range matching follows the overlap rule over Date_Bounds**
    - **Property 15: Event place option matches Empty/Has/Missing/Specific consistently with descendants**
    - **Property 16: Event source option matches event_citations() across all four contexts**
    - **Property 17: Cause of death is evaluated on the same death event as the rest of the condition**
    - **Validates: Requirements 12.2, 12.3, 12.4, 12.5, 12.7, 12.8, 12.9, 12.10, 12.14, 12.15, 13.3, 13.4, 13.5, 13.6, 13.7, 13.8, 13.11, 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8, 15.4, 15.5, 15.6, 15.7, 15.9, 15.10**
  - [x] 4.7 Write unit tests for event conditions
    - Has, Missing and Multiple; multiple sources on one event; several simultaneous conditions; ignored hidden fields; same-event matching; the marriage example of Requirement 11; the eight searches of Requirement 11.13 expressed only with Event_Conditions; migrated `socken` places found by the Place_Filter
    - _Requirements: 9.10, 11.9, 11.10, 11.13, 25.2, 25.6_
  - [x] 4.8 Create `relationships_eval.py`
    - Biological Parents options (Has both, Missing exactly one, Missing at least one, Missing both), Children, Partners, Siblings (Has/Missing), Ancestor_Filter and Descendant_Filter through `traverse` with the two independent checkboxes, AND of both filters
    - _Requirements: 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.9, 16.11, 16.12, 17.4, 17.5, 17.6, 17.7, 17.8, 17.9, 17.10, 17.11, 17.12, 17.13, 17.15_
  - [x] 4.9 Write property tests and unit tests for relationships
    - **Property 18: Biological_Parents, Children, Partners and Siblings reflect the relationship graph**
    - **Property 19: Ancestor/Descendant traversal is type-aware, start-inclusive, deduplicated and cycle-safe**
    - Add unit tests for every Biological Parents option, adoptive and foster parents not counting as biological, half-siblings, independent checkboxes, combining ancestors and descendants, and a start person excluded by another condition
    - **Validates: Requirements 16.2, 16.3, 16.4, 16.5, 16.7, 16.8, 16.9, 16.12, 17.4, 17.5, 17.6, 17.7, 17.8, 17.9, 17.10, 17.11, 17.12, 17.13, 25.3**
  - [x] 4.10 Create `dna_eval.py`
    - Profile existence (Has/Missing), DNA_Match_Filter through `dna_match_person_ids`, Cluster_Filter reusing `cluster_filter.py` with unchanged matching (case-insensitive substring over cluster names)
    - _Requirements: 18.2, 18.3, 18.6, 18.7, 18.8, 18.9, 18.10, 18.11, 18.14, 18.15_
  - [x] 4.11 Write property test and unit tests for DNA and Clusters
    - **Property 20: DNA_Match_Filter includes the selected person and every DNA-matched person exactly once**
    - Add unit tests for profile existence, a person with several profiles, both match directions, no duplicates, the Cluster_Filter, and combination with another tab
    - **Validates: Requirements 18.2, 18.3, 18.6, 18.7, 18.8, 18.9, 18.11, 18.14, 25.4**
  - [x] 4.12 Create `research_eval.py`
    - Delegate each person's decision to the existing `person_matches_research_filter` using the research index from the context; with no index every person has zero cases
    - _Requirements: 19.2, 19.3, 19.4, 19.10, 23.7_
  - [x] 4.13 Write property test and regression tests for Research Cases
    - **Property 21: Research case selector combinations agree with the existing oracle**
    - Add regression tests that run all 36 selector combinations and the no-index case against the existing expectations of `tests/test_ui/test_research_filter.py`
    - **Validates: Requirements 19.2, 19.3, 19.4, 19.10, 25.5**
  - [x] 4.14 Complete `FilterEvaluator.evaluate()`
    - Single entry point `evaluate(data, model) -> set[str]`: start from all person ids, intersect tab results in the order General, Events and Places, Relationships, DNA and Clusters, Research Cases, stop early on an empty set
    - Dangling person or place ids return an empty result for that condition without raising; the module imports no Qt and never mutates `ProjectData`
    - _Requirements: 9.11, 17.15, 22.5, 22.6, 23.1, 23.2, 23.4, 23.8_
  - [x] 4.15 Write property tests for evaluator-wide guarantees
    - **Property 22: Preserved General-tab fields agree with the previous filter** (uses the existing `filter_persons` as the oracle for Title, Given names, Surname and Occupation)
    - **Property 24: Memoised evaluation matches a naive, non-memoised evaluation, including on unsaved data**
    - **Property 25: Evaluation never mutates Project_Data**
    - **Property 26: A dangling person or place reference evaluates without error**
    - **Validates: Requirements 9.11, 17.15, 21.1, 21.2, 22.6, 23.1, 23.2, 23.8**
  - [x] 4.16 Write unit tests for combinations and data changes
    - The seven combinations of Requirement 25.6; evaluation against changed in-memory data after an edit; evaluation leaves the modified indicator and `ProjectData` unchanged; the old event-type and year-range searches reproduced with Event_Conditions
    - _Requirements: 21.3, 23.1, 23.2, 25.6, 25.9_

- [x] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. AppSettings persistence
  - [x] 6.1 Add `filter_dialog_state` to `AppSettings` and its serialization
    - New field `filter_dialog_state: dict[str, dict]` in `AppSettings`, written and read in `app_settings_io.py` with validation like `_deserialize_comparison_window_state` (drop anything that is not `dict[str, dict]`)
    - Pure helpers to save and restore the splitter sizes: a valid stored pair round-trips exactly; a missing, non-numeric or out-of-bounds value falls back to the default split without raising
    - Nothing is written to the project file
    - _Requirements: 3.7, 3.8, 23.3_
  - [x] 6.2 Write property and unit tests for splitter persistence
    - **Property 7: Splitter width-split round-trips through save and restore**
    - Add unit tests for the settings file round trip, an old settings file without the new key, invalid stored values, and a project save leaving no filter state in the project file
    - **Validates: Requirements 3.7, 3.8, 23.3, 25.10**

- [x] 7. Reusable widgets and package structure
  - [x] 7.1 Convert `filter_dialog.py` into the `filter_dialog/` package
    - Move the existing module with `smart_relocate` to `slaktbusken/ui/dialogs/filter_dialog/legacy_filter_dialog.py`; add `__init__.py` re-exporting the legacy `FilterDialog` so the import path `slaktbusken.ui.dialogs.filter_dialog.FilterDialog` keeps working; create the `widgets/` subpackage
    - No behavior change; existing tests keep passing
    - _Requirements: 21.5, 23.5, 23.6_
  - [x] 7.2 Create `FilterDateInput` in `filter_dialog/widgets/date_input.py`
    - Line-edit pair (Från/Till) using the pure parsing in `date_range.py`; reports unreadable text distinctly from a bad range with the approved Swedish messages
    - _Requirements: 12.1, 12.6, 12.11, 12.12, 23.7, 24.1_
  - [x] 7.3 Create `FilterPlaceSelector` in `filter_dialog/widgets/place_selector.py`
    - Subclass or reuse `SearchComboBox` for the existing place selection (no second implementation), placeholder "— Välj plats —", option list refreshable, an unresolved id shown as "(okänd plats)" without clearing the stored id
    - _Requirements: 9.2, 9.3, 9.11, 13.12, 23.7, 23.8_
  - [x] 7.4 Create `FilterPersonSelector` in `filter_dialog/widgets/person_selector.py`
    - Wrap the existing `PersonSearchWidget`, with an optional candidate restriction (DNA_Match_Filter offers only persons with a `DnaProfile`), placeholder "— Välj person —", an unresolved id shown as "(saknad person)" without clearing the stored id
    - _Requirements: 17.1, 17.2, 17.15, 18.4, 18.5, 23.7, 23.8_
  - [x] 7.5 Write GUI tests for the widgets and regression tests for the reused ones
    - Date input errors, place and person selector placeholders, unresolved indication, candidate restriction; the place selector in the event editor, residence editor and residents dialog and `PersonSearchWidget` users behave unchanged
    - _Requirements: 12.11, 12.12, 18.5, 23.7, 23.8, 25.11_

- [x] 8. Tab widgets
  - [x] 8.1 Create `GeneralTab` in `general_tab.py`
    - Fields Förnamn, Efternamn, Födelseefternamn, Kön (Alla, Man, Kvinna, Annat, Okänt), Titel, Yrke, Anteckningar with the length limits; reads and writes `GeneralSettings`; emits a change signal; can focus the field named by an `ActiveCondition` focus hint
    - _Requirements: 7.1, 7.5, 7.7, 8.1, 8.3, 8.8, 8.9, 23.5_
  - [x] 8.2 Create `EventsPlacesTab` and `EventConditionRow` in `events_places_tab.py`
    - Place_Filter, the add control (disabled with the tooltip "Högst 20 händelsevillkor kan läggas till." at 20), one row per `EventCondition` with Condition_Type, event type, `FilterDateInput`, place option with `FilterPlaceSelector`, source option, cause of death option and text, and the remove button
    - Field visibility follows Condition_Type and event type; hidden fields keep their values but are ignored; `EventConditionRow` is a stateless row view owned by the one tab class
    - _Requirements: 9.1, 9.2, 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9, 10.10, 10.11, 10.12, 10.13, 13.1, 13.2, 14.1, 15.1, 15.2, 15.3, 15.8, 15.11, 15.13, 23.5_
  - [x] 8.3 Create `RelationshipsTab` in `relationships_tab.py`
    - Biologiska föräldrar, Barn, Partner, Syskon, and the Ancestor_Filter and Descendant_Filter sections with `FilterPersonSelector` and the two checkboxes, unchecked and empty by default
    - _Requirements: 16.1, 16.6, 17.1, 17.2, 17.3, 17.15, 23.5_
  - [x] 8.4 Create `DnaClustersTab` in `dna_clusters_tab.py`
    - DNA-profil options, DNA-träff med selector limited to persons with a profile, Kluster field with the existing cluster-name autocomplete (same suggestions for the same input); no list of the selected person's profiles
    - _Requirements: 18.1, 18.4, 18.5, 18.12, 18.14, 21.4, 23.5_
  - [x] 8.5 Create `ResearchCasesTab` in `research_cases_tab.py`
    - The three selectors with their existing labels and options; "Saknar forskningsärenden" resets Status and Actions to their first option, disables them and sets the tooltip; changing away re-enables them and removes the tooltip
    - _Requirements: 19.1, 19.5, 19.6, 19.7, 19.9, 23.5_
  - [x] 8.6 Write GUI tests for `GeneralTab`
    - Fields write to the model, whitespace-only text stays neutral, gender options, focus hint
    - _Requirements: 7.1, 7.7, 25.1_
  - [x] 8.7 Write GUI tests for `EventsPlacesTab`
    - Add and remove conditions, the cap and tooltip at 20, field visibility per Condition_Type and event type, hidden values retained, unresolved place indication, invalid range inputs
    - _Requirements: 10.1, 10.2, 10.5, 10.6, 10.7, 13.1, 15.1, 15.13, 25.7_
  - [x] 8.8 Write GUI tests for `RelationshipsTab` and `DnaClustersTab`
    - Defaults, selector candidate restriction, checkbox independence, cluster autocomplete suggestions equal to the legacy dialog's for the same input, unresolved person indication
    - _Requirements: 17.3, 17.15, 18.4, 18.5, 18.14, 21.4, 25.4, 25.7_
  - [x] 8.9 Write GUI tests for `ResearchCasesTab`
    - Enable/disable and tooltip behavior, reset to the first option on "Saknar forskningsärenden", options and labels unchanged, following the `TestDialog` pattern in `tests/test_ui/test_research_filter.py`
    - _Requirements: 19.1, 19.5, 19.6, 19.9, 25.5_

- [x] 9. Sidebar
  - [x] 9.1 Create `Sidebar` in `sidebar.py`
    - Heading "Aktiva filter (N)", one entry per `ActiveCondition` with description and a remove button (tooltip "Ta bort detta villkor"), the note "Alla villkor kombineras med OCH" while at least one entry is listed, the "Rensa alla filter" link; clicking an entry emits the tab and focus hint; remove calls the entry's reset closure; clear all calls `reset_all`; entries of a missing person or place show the unresolved indication
    - An entry whose condition no longer exists is removed without changing the shown tab or the Edited_State
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.12, 5.1, 5.5, 5.6, 5.7, 5.8, 5.10, 9.11, 17.15_
  - [x] 9.2 Write property test and GUI tests for the Sidebar
    - **Property 6: Sidebar entries mirror Active_Conditions and stay within length**
    - Add GUI tests for heading, entries, remove, clear all, the AND note, and the stale-entry case
    - **Validates: Requirements 4.2, 4.3, 4.4, 4.12, 5.5, 5.8, 5.10, 25.7**

- [ ] 10. Filter dialog
  - [x] 10.1 Create the new `FilterDialog` shell in `filter_dialog/filter_dialog.py`
    - Five tabs in the order Allmänt, Händelser och platser, Släktskap, DNA och Kluster, Forskningsärenden, labels with "{label} ({N})" only when N is above zero, updated on every change; Sidebar beside the tabs in a splitter; minimum size 640 by 480; scrollable tab content and an independently scrollable Sidebar; first shown on the General tab
    - Sidebar click opens the tab and focuses the field; switching tabs keeps all settings; the old `legacy_filter_dialog.py` is still in place until task 13.5
    - _Requirements: 2.1, 2.11, 3.1, 3.2, 3.3, 3.12, 5.1, 5.2, 23.5_
  - [x] 10.2 Add OK, Apply, Cancel, validation and error handling
    - Buttons Avbryt, Verkställ, OK; `filter_applied = Signal(FilterModel)`; delegate to `FilterStatePair`; validate every Event_Condition date range before copying; show the approved Swedish messages and keep the dialog open without changing Edited or Applied on a validation or evaluation failure ("Filtret kunde inte tillämpas."); `closeEvent` behaves as Cancel; zero evaluations while editing
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.9, 6.15, 12.11, 12.12, 22.4_
  - [x] 10.3 Wire geometry and splitter persistence
    - Restore the recorded position and size through `window_geometry`, restore the splitter sizes from `filter_dialog_state` with silent fallback to the default split, record both on hide and on Cancel
    - _Requirements: 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11_
  - [x] 10.4 Add `set_project_data()`
    - Refresh the place and person selector option lists when the dialog is shown after a data change, without touching the selected ids in the Edited_State; unresolved ids keep their indication and every control stays enabled
    - _Requirements: 23.8_
  - [x] 10.5 Write GUI tests for the dialog layout and Sidebar interaction
    - Five tabs in order, tab label counts, the Sidebar outside the tab content, constant dialog size across tabs, scrollable areas, first shown on the General tab, a Sidebar click shows the tab and focuses the field within 200 ms, a stale entry is removed without changing the tab
    - _Requirements: 2.1, 2.11, 3.2, 3.3, 3.12, 5.1, 5.10, 25.7_
  - [x] 10.6 Write GUI tests for apply and cancel
    - Edits leave the displayed list unchanged until applied; OK closes and emits; Apply emits and stays open; Cancel discards; the close button acts as Cancel; Cancel after Apply restores the Applied_State; clear all; invalid date range, unreadable date and an evaluator exception each leave the dialog open and both states unchanged
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.9, 6.15, 25.8_
  - [x] 10.7 Write GUI tests for geometry and splitter persistence
    - Position and size restored, split saved and restored, both kept after Cancel, fallback to the default split on missing or invalid stored values
    - _Requirements: 3.4, 3.5, 3.6, 3.7, 3.8, 25.7_

- [x] 11. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 12. PersonListPanel and main window integration
  - [x] 12.1 Integrate the evaluator and the new dialog in `PersonListPanel`
    - Replace `apply_filter(FilterCriteria)` with `apply_filter_model(FilterModel)`; `_recompute_filtered_ids()` calls `FilterEvaluator.evaluate` on the live `ProjectData`; derive `_filtered_list` from the result and `_display_list`; re-evaluate exactly once per apply, view switch and data change; connect the new `filter_applied` signal
    - Filter button text "Filter... ✓" while the Applied_State has at least one Active_Condition, "Filter..." otherwise, no count; the person counter, the "Visa filtrerade"/"Visa alla" toggle and the "Filtrera på DNA-träffar" and "Filtrera källans personer" actions stay unchanged and independent of the `FilterModel`; lineage dots unchanged
    - _Requirements: 6.8, 20.1, 20.2, 20.3, 20.4, 20.5, 20.6, 20.7, 20.8, 20.9, 20.10, 20.11, 20.12, 22.1, 22.2, 22.3_
  - [x] 12.2 Update the remaining call sites of the old dialog and signal
    - Search the repository for users of `FilterDialog`, `filter_applied`, `FilterCriteria` and `apply_filter`; switch the application code to the new dialog and signal payload
    - _Requirements: 21.7, 23.6, 23.7_
  - [x] 12.3 Write integration tests for the person list
    - Button text with and without an active filter, counter formats in both views, toggle texts, no clear-all button, an evaluation spy showing one evaluation per apply, switch and data change and zero while editing, filtering on unsaved data after an edit, the person-id filters unchanged next to an applied `FilterModel`
    - _Requirements: 20.2, 20.3, 20.4, 20.5, 20.8, 20.9, 20.10, 22.1, 22.2, 22.3, 22.4, 25.8, 25.9_

- [x] 13. Removal of old APIs and migration of existing tests
  - [x] 13.1 Migrate `tests/test_ui/test_person_list_filter.py`
    - Rewrite `test_filter_persons_matches_all_criteria`, `test_empty_filter_returns_all`, `test_filter_result_is_subset`, `test_title_filter_is_case_insensitive`, `test_event_type_filter` and `test_year_in_range_consistency` against `FilterModel` and `FilterEvaluator` (the title case-insensitivity test is covered through Property 22 coverage); replace `test_parish_filter_includes_sub_place_events`, `test_person_parish_filter_through_event_hierarchy` and the `get_parish_place_ids`/`get_person_parish_names` assertions with id-based Place_Filter tests; leave every other test in the file unchanged
    - _Requirements: 21.5, 21.6, 25.1, 25.2_
  - [x] 13.2 Migrate `tests/test_ui/test_research_filter.py`
    - Rewrite the `_run()` helper to build a `FilterModel` with only research fields and call `FilterEvaluator.evaluate`; update `TestDialog::test_selection_reaches_criteria_and_clear_resets` and `TestDialog::test_none_disables_and_resets_the_dependent_filters` to the `ResearchCasesTab` widget path and the `FilterModel` signal payload; `TestExistence`, `TestStatus`, `TestActions`, `TestSameCaseRule` and `TestOtherFilters` keep their expectations
    - _Requirements: 19.2, 21.5, 21.6, 25.5_
  - [x] 13.3 Migrate `tests/test_ui/test_personlista_enhancements_properties.py`
    - Re-express the given-name, surname and cluster-substring properties against `FilterModel` and `FilterEvaluator`, keeping the same asserted behavior
    - _Requirements: 18.14, 21.2, 21.5, 21.6_
  - [x] 13.4 Migrate any other tests found by the repository-wide search of task 12.2
    - Move assertions on `FilterCriteria` fields to `FilterModel` fields; no test outside the design's table changes behavior
    - _Requirements: 21.5, 21.6, 21.7_
  - [x] 13.5 Remove the old APIs
    - Before deleting, freeze the Property 22 oracle: copy the preserved Title, Given names, Surname and Occupation matching of `filter_persons` into a test-local reference function, and confirm in the same run that it agrees with `filter_persons`
    - Remove `FilterCriteria`, `filter_persons`, `_year_in_range` and the parish helpers `get_parish_place_ids`/`get_person_parish_names` (after a repository-wide search shows no other user), and delete `legacy_filter_dialog.py` together with its re-export in `filter_dialog/__init__.py`; keep `build_person_display_list` and `PersonDisplayInfo` unchanged
    - _Requirements: 9.1, 21.3, 21.7, 23.7_
  - [x] 13.6 Write regression tests for preserved behavior
    - Existing title, given name, surname, occupation and cluster behavior unchanged; each old event-type checkbox and year-range search reproduced as an Event_Condition with the same result; `build_person_display_list`, columns, candidate and research indicators and DNA company icons unchanged
    - _Requirements: 21.1, 21.2, 21.3, 21.4, 21.5, 25.5_

- [x] 14. Performance test
  - [x] 14.1 Write the filter performance test
    - Generate a project of 3,500 persons and about 16,600 events with `tests/benchmarks/synthetic_project.generate_project`, following the placement and style of `test_person_list_performance.py`
    - Evaluate a `FilterModel` with 3 Event_Conditions (a Has with a date range, a Missing, a Multiple), one Ancestor_Filter and one Descendant_Filter rooted at a mid-tree person; record the measured time in milliseconds and fail above the design's limit of 1,000 ms; no existing test is weakened or removed
    - _Requirements: 22.5, 22.9, 22.10, 22.11_

- [x] 15. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 16. Follow-up changes after review
  - [x] 16.1 Reset the filter when a project is opened, created, loaded or closed
    - Call `PersonListPanel.reset_filter_model()` from every path in `slaktbusken/app.py` (and `main_window.py` if needed) that opens, creates, loads or closes a project: open over an open project, open recent, startup project, GEDCOM import that creates a project, new project and close project
    - Do not call it on ordinary refreshes after edits; the Applied_State stays unchanged there
    - After the reset the person list shows all persons, the counter shows `Antal personer: N` and the filter button text is "Filter..."
    - Add tests: filter applied, project opened through the real code path, filter reset (button text "Filter...", list unfiltered); filter applied, ordinary refresh, filter kept
    - _Requirements: 20.5, 20.13, 20.14_
  - [x] 16.2 Move `FILTER_DIALOG_TITLE` into `swedish_locale.py`
    - Move `FILTER_DIALOG_TITLE` from `slaktbusken/ui/dialogs/filter_dialog/filter_dialog.py` to `slaktbusken/ui/swedish_locale.py` next to the other filter constants, import it in the dialog and update the tests that import it
    - _Requirements: 24.1, 24.2_

- [x] 17. Siblings option 'Har biologiska'
  - [x] 17.1 Add the 'Har biologiska' option for Siblings
    - Model: add `biological_siblings` to `slaktbusken/model/filtering/relationship_traversal.py` (other persons sharing at least one parent through `biological` `ParentChildLink` records on both sides, full and half siblings, the person itself excluded) and expose it through `EvaluationContext`; the existing `siblings` (any parentage type) stays unchanged
    - `relationships_eval.py`: Siblings keys `all`, `has_biological` (new, via `biological_siblings`), `has` (existing, any type, unchanged) and `missing` (no sibling of any kind, unchanged); `FilterModel.siblings` keeps `"all"` as default and Children, Partners and the other settings stay unchanged
    - Labels in `slaktbusken/ui/swedish_locale.py`: add `FILTER_SIBLINGS_LABELS` with `all` "Alla", `has_biological` "Har biologiska", `has` "Har biologiska, adoptiv och/eller foster" and `missing` "Saknar"; keep `FILTER_HAS_MISSING_LABELS` for Children and Partners; use `FILTER_SIBLINGS_LABELS` for the Siblings combo in `RelationshipsTab` (Siblings only) and for the Sidebar entry description
    - Tests: extend Property 18 with the `has_biological` option (including a parent that is biological for one side and adoptive or foster for the other); unit tests for full sibling, half-sibling, shared adoptive or foster parent, no sibling and the person itself excluded; GUI tests of the `RelationshipsTab` Siblings combo (four options and keys, Children and Partners unchanged) and the Sidebar entry text; one integration test through the dialog applying "Har biologiska" and checking the person list
    - _Requirements: 16.6, 16.9, 16.13, 24.1, 24.2, 25.3_

- [x] 18. Person selector display
  - [x] 18.1 Show birth and death years and no internal ids in the filter person selectors
    - Implementation: in `slaktbusken/ui/dialogs/filter_dialog/widgets/person_selector.py` (`FilterPersonSelector` / `PersonSearchWidget` usage), feed the selectors through `set_persons` from `RelationshipsTab`, `DnaClustersTab` and `FilterDialog.set_project_data`, reusing the existing helper that the standard person selectors use for labels such as "Anders Andersson (1870–1943)" and "Anders Andersson (1808–)"; never show ids such as `person_16` in the list or in the field
    - Tests: GUI tests of the label format with birth and death years, that no text contains a `person_` id, that the DNA selector restriction (only persons with a `DnaProfile`) still works, and that the missing-person indication "(saknad person)" still works
    - _Requirements: 17.16, 18.5, 18.16, 17.15, 23.8_

- [x] 19. Event type order
  - [x] 19.1 Show the event types in the agreed order
    - Implementation: add a display-order constant (tuple of existing event type keys, e.g. `EVENT_TYPE_DISPLAY_ORDER` in `slaktbusken/ui/swedish_locale.py`) and use it to order the event type combo in the Events tab (`EventConditionRow`) and anywhere else the filter lists event types: "Alla händelsetyper" first, then the types in the order of Requirement 10.16, then all other types from `EVENT_TYPE_LABELS` (and project data) in their existing order; the set of types still comes from the existing definitions and the order elsewhere in the application is unchanged
    - Tests: GUI test of the combo order including "Alla händelsetyper" first, unknown types last in their existing order, no duplicates, and every type of `EVENT_TYPE_LABELS` still present
    - _Requirements: 10.6, 10.11, 10.12, 10.16_

  - [x] 19.2 Use the agreed event type order in the event editor and other event type selectors
    - Implementation: fill the type combo of `slaktbusken/ui/editors/event_editor.py` through the shared ordering helper (`ordered_event_type_items` in `ui/swedish_locale.py`), which accepts the editor's own type list `ALL_EVENT_TYPES` so that types missing from `EVENT_TYPE_LABELS` keep working; types not in `EVENT_TYPE_DISPLAY_ORDER` follow the listed ones in their existing order; grep the app for other event type choice lists (combos, menus, `QInputDialog` lists) and apply the same order there; do not change which types exist, their keys or the stored data
    - Tests: event editor combo order (listed types first in the agreed order, unlisted types after in existing order, no duplicates, all types of `ALL_EVENT_TYPES` present), the add-event dialog opened from the person editor shows the same order, and the existing event editor tests stay green
    - _Requirements: 10.16, 10.17_

- [x] 20. Test stability
  - [x] 20.1 Find and fix the heap corruption crash in the filter dialog UI tests
    - Implementation: reproduce with all `tests/test_ui/test_filter_*.py` in one pytest process, which ends with Windows fatal exception 0xc0000374 in `GeneralTab.__init__` called from `FilterDialog.__init__` in `tests/test_ui/test_filter_dialog_geometry.py`, right after the 17 tests of `test_filter_dialog_apply_cancel.py`; bisect which test or code path corrupts memory (candidates: the `sys.excepthook` swap and a raising slot connected to `filter_applied` in `FilterDialog._apply_and_emit`, `QMessageBox.warning` patches, dialogs and widgets deleted while signals are pending, `Sidebar`/`EventsPlacesTab` `deleteLater`/`setParent(None)` handling, `WindowGeometryKeeper` installed on the `QApplication` in the geometry tests); fix the cause in production code or in the tests (e.g. proper cleanup of dialogs with `close()`/`deleteLater` and `processEvents`, avoiding raising through PySide signals by catching in a Python wrapper); verify with repeated runs of the whole `tests/test_ui` folder
    - _Requirements: 25.7, 25.8_

- [x] 21. Context actions set the filter
  - [x] 21.1 Add the Source_Filter to the model and the evaluator
    - Add `source_id: Optional[str] = None` to `EventsPlacesSettings` (Neutral_State `None`) with an `ActiveCondition` (key `events_places.source`, tab `events_places`, description "Källa: <title>" with the title shortened to about 60 characters plus "…" so the entry stays at most 100 characters, full title in a new `tooltip` field, "(okänd källa)" when the resolver finds no source) and a reset that touches only `source_id`
    - Add `EvaluationContext.source_person_ids(source_id)`, memoised per source id, that calls `services/source_stats.compute_usage_stats(source_id, events, residences).person_ids` once per evaluation without reimplementing it; an unknown source id gives the empty set; evaluate it in the Events and Places step of `events_eval.py`
    - Add the labels "Källa", "— Välj källa —", "(okänd källa)" to `swedish_locale.py`
    - Extend the shared strategies with a `source_id` setting and sources in `ProjectData`
    - Add **Property 27: Source_Filter equals the usage statistics person ids** (Hypothesis, at least 100 examples, tagged `Feature: extend-filter, Property 27: ...`), and extend Properties 1, 2, 24, 25 and 26 generators with the new setting
    - Add unit tests: Tab_Count and Total_Count with the Source_Filter, reset leaves other settings unchanged, description truncation to at most 100 characters, unknown source id, AND combination with the Place_Filter, one `compute_usage_stats` call per evaluation
    - **Validates: Requirements 1.3, 1.10, 4.4, 4.8, 22.5, 26.2, 26.3, 26.4, 26.7, 26.8, 25.12**
    - _Requirements: 1.3, 1.10, 4.4, 4.8, 22.5, 26.2, 26.3, 26.4, 26.7, 26.8, 25.12_
  - [x] 21.2 Add the source selector and the Sidebar tooltip to the dialog
    - Create `widgets/source_selector.py` with `FilterSourceSelector(SearchComboBox)`: sources listed by title, placeholder "— Välj källa —", an id without a source shown as "(okänd källa)" without clearing the stored id
    - Add it to `EventsPlacesTab` next to the Place_Filter, reading and writing `EventsPlacesSettings.source_id`, with focus hint support and a change signal
    - `FilterDialog.set_project_data` refreshes the selector with the sources and keeps the selected id; add a source entry to the name resolver used for Sidebar descriptions; `FilterDialog.set_applied_model(model)` sets `_applied` and `_edited` to clones and refreshes tabs and Sidebar
    - `Sidebar` shows the `ActiveCondition.tooltip` as tooltip of the entry; removing the entry resets `source_id` to `None`
    - Add GUI tests: selector contents and placeholder, selecting and clearing, refresh through `set_project_data` keeping the id, "(okänd källa)", Sidebar entry text, truncation and tooltip, click on the entry opening the Events and Places tab, remove, Tab_Count in the tab label
    - _Requirements: 2.9, 4.4, 5.1, 5.5, 23.8, 26.1, 26.4, 26.5, 26.7, 26.8, 25.12_
  - [x] 21.3 Build and apply the filter model in `app.py`
    - `_handle_filter_dna_matches`: keep the message "Personen har inga DNA-profiler registrerade." and change nothing for a person without `DnaProfile`; otherwise build `FilterModel()` with `dna_clusters.dna_match_person_id` set to the right-clicked person, call `PersonListPanel.apply_filter_model` (replaces the whole Applied_State, filtered view, button "Filter... ✓", counter "(M)"), update the open dialog with `set_applied_model`, and select the person as today
    - `_filter_persons_by_source`: build `FilterModel()` with `events_places.source_id` set to the source id and apply it the same way
    - Remove `apply_person_id_filter` and `apply_dna_match_filter` from `PersonListPanel`; search the code base for any remaining caller and migrate or delete it
    - Update `tests/test_ui/test_source_editor_filter_persons.py`, `tests/test_ui/test_filter_preserved_behavior.py` and `tests/test_ui/test_person_list_filter_integration.py` where they use `apply_person_id_filter` or `apply_dna_match_filter`, so they use the actions or `apply_filter_model`
    - Add integration tests: both actions replace a previously applied filter, result equals the person plus DNA-matched persons and `compute_usage_stats(...).person_ids`, person without DNA profile changes nothing and shows the message, the dialog shows "DNA-träff med: <name (years)>" and "Källa: <title>" when open and when opened later, "Visa alla" then "Visa filtrerade" keeps the applied model, the filter is reset when a project is opened, created or closed
    - _Requirements: 18.17, 18.18, 18.19, 18.20, 20.5, 20.10, 20.13, 20.15, 26.6, 25.8, 25.12_

- [x] 22. Sidebar entry wrapping

  - [x] 22.1 Wrap long Sidebar entries so the remove button stays visible
    - Implementation in `ui/dialogs/filter_dialog/sidebar.py`: replace the entry `QPushButton` with a word-wrapping clickable widget (for example a `QLabel` with `setWordWrap(True)` that emits a click signal) that keeps the object name and the test API (`entry_texts`, `entry_tooltips`, click to select the tab, and the `findChildren` lookups the tests use); update the tests that look up `QPushButton` entries accordingly
    - Set `Qt.ScrollBarAlwaysOff` for the horizontal scroll bar of the scroll area and tie the entries widget width to the viewport width (`setWidgetResizable(True)` and a minimum width of 0 for the entries widget)
    - Put each entry in a row with the label stretching and the remove button at the right edge, top-aligned (`Qt.AlignTop`); keep the full text as the tooltip
    - Long words without spaces must not push the remove button out: allow wrapping anywhere when needed (for example insert zero-width spaces for display only, or use a label with `QTextOption.WrapAtWordBoundaryOrAnywhere`), while `entry_texts` still returns the real text
    - Tests (GUI): at a narrow and at a wide Sidebar width the geometry of the remove button lies inside the scroll area viewport and the horizontal scroll bar is not visible; the label height grows (multiple lines) for a long source title and for a long text without spaces; clicking an entry still selects its tab and the remove button still resets the condition; update the existing sidebar and dialog tests
    - _Requirements: 4.13, 4.3, 4.4, 5.1, 5.2_

## Notes

- All tasks, including all tests, are required. Tasks 13.1 to 13.4 keep the existing test suite working after the API change and each is allowed by the design's "Existing tests that must change" table (OQ-3, OQ-4, Requirement 21.7).
- Each task references specific requirements for traceability; requirement numbers refer to `requirements.md`, property numbers to `design.md`.
- Property tests follow the pattern of `tests/test_ui/test_person_list_filter.py` and use the shared strategies of task 1.5 plus new composites for family graphs, place hierarchies and DNA profile sets with cycles and `parent_id = None` links.
- Evaluator modules are split per tab (`general_eval.py`, `events_eval.py`, `relationships_eval.py`, `dna_eval.py`, `research_eval.py`) so the tab evaluators can be built in parallel; `evaluator.py` only orchestrates and holds `EvaluationContext`.
- `FilterStatePair` (task 1.4) is an addition that the design implies in Property 8 ("a pure model of the Edited/Applied pair"); `FilterDialog` delegates to it.
- Decisions recorded in the design and used here: Apply button "Verkställ", filter-active indicator "Filter... ✓", `EventConditionRow` alongside `EventsPlacesTab`, and the approved texts "(saknad person)", "(okänd plats)" and the two date validation messages.
- The project file format and `ProjectData` are unchanged; the only persisted addition is `AppSettings.filter_dialog_state`.
- No performance measure beyond the per-evaluation `EvaluationContext` is added without a recorded measurement (Requirement 22.7).
- Do not commit as part of any task unless the user asks.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "3.1", "3.2", "3.3", "3.4", "6.1", "7.1"] },
    { "id": 1, "tasks": ["1.2", "3.5", "3.6", "3.7", "6.2", "7.2", "7.3", "7.4"] },
    { "id": 2, "tasks": ["1.3", "3.8", "4.1", "4.8", "4.10", "4.12", "7.5", "8.1", "8.3", "8.4", "8.5"] },
    { "id": 3, "tasks": ["1.4", "1.5", "4.2", "4.3", "4.9", "4.11", "4.13", "8.2", "8.6", "8.8", "8.9", "9.1"] },
    { "id": 4, "tasks": ["1.6", "1.7", "1.8", "1.9", "4.4", "8.7"] },
    { "id": 5, "tasks": ["4.5", "4.6", "4.7", "4.14", "9.2", "10.1"] },
    { "id": 6, "tasks": ["4.15", "4.16", "10.2", "10.5", "13.1", "13.3", "14.1"] },
    { "id": 7, "tasks": ["10.3", "10.6", "12.1", "13.2"] },
    { "id": 8, "tasks": ["10.4", "10.7", "12.2"] },
    { "id": 9, "tasks": ["12.3", "13.4"] },
    { "id": 10, "tasks": ["13.5"] },
    { "id": 11, "tasks": ["13.6"] },
    { "id": 12, "tasks": ["16.1", "16.2"] },
    { "id": 13, "tasks": ["17.1"] },
    { "id": 14, "tasks": ["18.1", "19.1"] },
    { "id": 15, "tasks": ["19.2"] },
    { "id": 16, "tasks": ["20.1"] },
    { "id": 17, "tasks": ["21.1"] },
    { "id": 18, "tasks": ["21.2", "21.3"] },
    { "id": 19, "tasks": ["22.1"] }
  ]
}
```
