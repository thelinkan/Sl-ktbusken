# Design Document

## Overview

The redesigned Filter_Dialog replaces `ui/dialogs/filter_dialog.py` and the pure functions `FilterCriteria`/`filter_persons` in `ui/person_list_panel.py` with a Qt-free `FilterModel`, five tab widgets, a Sidebar, and the existing Edited/Applied split expressed as two `FilterModel` instances. The dialog keeps the non-modal, reused-instance pattern of the current `FilterDialog` and the existing `PersonListPanel` integration points (`apply_filter`, the toggle button, the person counter), but the evaluator now works directly against `ProjectData` instead of the pre-flattened `PersonDisplayInfo` rows, because several new conditions (events, places, relationships, DNA matches) need event, family and DNA data that `PersonDisplayInfo` does not carry.

This design follows the layering the `research-cases` and `place-hierarchy-levels` specs established: a pure model/evaluator package with no Qt import, a thin services layer for relationship and place traversal, and Qt widgets that only read and write the model. It also follows Requirement 23.4 (no Qt import in the filter logic) and Requirement 23.5 (one widget class per tab).

Target version: 0.4.0 application release; the project file format is unchanged (OQ-1).

## Architecture

```mermaid
graph TD
    subgraph Pure, no Qt - slaktbusken/model/filtering/
        FM[FilterModel]
        EC[EventCondition]
        EV[FilterEvaluator]
        CTX[EvaluationContext]
        PH[PlaceHierarchyIndex]
        RT[RelationshipTraversal]
    end

    subgraph Existing pure modules reused
        DS[date_semantics.date_bounds]
        ECIT[event_citations.event_citations]
        CF[cluster_filter]
        RIX[services/research_index.ResearchIndex]
        GB[relationship/graph_builder]
        LC[services/lineage_computer.LineageComputer]
    end

    subgraph Qt UI - slaktbusken/ui/dialogs/filter_dialog/
        FD[FilterDialog]
        T1[GeneralTab]
        T2[EventsPlacesTab]
        T3[RelationshipsTab]
        T4[DnaClustersTab]
        T5[ResearchCasesTab]
        SB[Sidebar]
        PS[FilterPlaceSelector]
        PSN[FilterPersonSelector]
        DI[FilterDateInput]
    end

    PersonListPanel --> FD
    PersonListPanel --> EV
    FD --> FM
    T1 & T2 & T3 & T4 & T5 --> FM
    SB --> FM
    T2 --> PS
    T2 --> DI
    T3 --> PSN
    T4 --> PSN
    EV --> FM
    EV --> CTX
    CTX --> DS
    CTX --> ECIT
    CTX --> PH
    CTX --> RT
    RT --> GB
    EV --> CF
    EV --> RIX
    LC -. unchanged, separate .- PersonListPanel
```

`FilterEvaluator.evaluate(project_data, filter_model) -> set[person_id]` is the single entry point `PersonListPanel` calls. It is pure and Qt-free, so it is testable without a `QApplication` (Requirement 23.4) and is called at most once per apply/switch/data-change action (Requirement 22.1–22.4).

### Why a new evaluator instead of extending `filter_persons`

`filter_persons` works on `PersonDisplayInfo`, which is a flattened, per-person projection built once per refresh and missing events, families, and DNA data. Requirements 10–18 need per-event and per-relationship detail (same-event matching, Descendant_Place expansion, ancestor/descendant traversal, DNA match lookup) that cannot be reconstructed from `PersonDisplayInfo` without re-deriving data `ProjectData` already holds. Extending `PersonDisplayInfo` with every new field (event list, family memberships, DNA profile ids) would duplicate `ProjectData` almost entirely and still force the Place_Filter and Event_Condition to re-flatten event/family data per person per refresh, which conflicts with Requirement 22.5 (compute each relationship traversal and place expansion at most once per evaluation). The design therefore introduces a separate evaluator that reads `ProjectData` directly, and keeps `PersonDisplayInfo`/`build_person_display_list` unchanged for display purposes (name, dates, columns) since nothing in the requirements asks to change the person list's displayed columns.

`filter_persons`, `FilterCriteria` and `FilterDialog.filter_applied`'s current signal type are removed per Requirement 21.7, which explicitly waives backward compatibility with these three APIs.

## Components and Interfaces

### 1. `slaktbusken/model/filtering/filter_model.py` — `FilterModel`

Pure dataclass bundle, one field (or nested dataclass) per tab's settings, plus the `EventCondition` list. No Qt import.

```python
@dataclass
class FilterModel:
    general: GeneralSettings = field(default_factory=GeneralSettings)
    events_places: EventsPlacesSettings = field(default_factory=EventsPlacesSettings)
    relationships: RelationshipSettings = field(default_factory=RelationshipSettings)
    dna_clusters: DnaClusterSettings = field(default_factory=DnaClusterSettings)
    research: ResearchSettings = field(default_factory=ResearchSettings)

    def tab_count(self, tab: str) -> int: ...
    def total_count(self) -> int: ...
    def active_conditions(self) -> list[ActiveCondition]: ...
    def reset_all(self) -> None: ...
    def clone(self) -> "FilterModel": ...   # deep copy, used for Edited/Applied split
```

Each per-tab settings dataclass (`GeneralSettings`, `EventsPlacesSettings`, ...) exposes its own `active_conditions() -> list[ActiveCondition]` and `reset()`, and `FilterModel.active_conditions()`/`tab_count()`/`total_count()` delegate to them (Requirement 1.3–1.5). This satisfies Requirement 1.10 (adding a new setting touches only its own tab's dataclass and nothing else) because each tab dataclass's `active_conditions`/`reset` is self-contained — a new field is added as a new `ActiveCondition` entry with no change to sibling fields, and the model never duplicates the Tab_Count/Total_Count anywhere else (Requirement 1.9 is satisfied for the same reason: the dialog calls `tab_count`/`total_count`/`active_conditions` at render time instead of caching a copy).

```python
@dataclass(frozen=True)
class ActiveCondition:
    """One entry the Sidebar lists."""
    key: str              # stable identity, e.g. "general.given", "events_places.conditions[3]"
    tab: str              # "general" | "events_places" | "relationships" | "dna_clusters" | "research"
    description: str      # Swedish, <=100 chars, already truncated
    reset: Callable[[FilterModel], None]
    focus_hint: str        # which control to focus, read by the tab widget
```

`ActiveCondition.reset` is a bound closure capturing the owning settings object, not the whole `FilterModel`, so Requirement 1.3 ("without changing any other setting") holds structurally — resetting one condition can only mutate the field(s) it closes over.

**Neutral_State representation (Requirement 1.2).** Every field's neutral value is a sentinel that cannot also represent an active value:
- Free text fields (given, surname, title, occupation, notes, birth surname, cause-of-death text, cluster name): `""` (after `.strip()`) is neutral; any non-blank text is active. This matches the existing `filter_persons` convention. For the Given names field the asterisk is removed before the check, so a text of only `*` and whitespace is neutral too (Requirement 7.11, OQ-27).
- Enum-like settings (gender, Biological Parents, Children/Partners/Siblings, profile existence, place option, source option, cause-of-death option, Condition_Type, research selectors): a dedicated `ALL`/`HAS`/... value acts as the first, neutral member — modelled as `str` literals (`"all"`, `"has"`, ...) matching the existing research-filter convention (`research_existence = "all"`), not booleans, so "no restriction" is never confused with a real option.
- Place/person/source selections (Place_Filter, Event_Condition place, Ancestor_Filter/Descendant_Filter person, DNA_Match_Filter person, Source_Filter `EventsPlacesSettings.source_id`): `Optional[str]` place/person/source id; `None` is neutral. An empty string is never used here, which keeps "no selection" distinct from a (theoretically impossible) empty id.
- `Event_Condition` list: neutral is the empty list; a freshly added condition is immediately active per Requirement 10.13 (an all-neutral-fields Has condition still restricts by event type), so there is no separate "neutral individual condition" state — presence in the list is itself the active signal.
- Dates (event condition from/to): `Optional[str]` ISO text; `None` is neutral.

### 2. `slaktbusken/model/filtering/event_condition.py` — `EventCondition`

```python
@dataclass
class EventCondition:
    condition_type: str = "has"          # "has" | "missing" | "multiple"
    event_type: str = "all"              # event type key, or "all" (All_Event_Types)
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    place_option: str = "empty"          # "empty" | "has" | "missing" | "specific"
    place_id: Optional[str] = None
    source_option: str = "all"           # "all" | "has" | "missing"
    cause_of_death_option: str = "all"   # "all" | "has" | "missing" | "specific"
    cause_of_death_text: str = ""
```

`EventsPlacesSettings.conditions: list[EventCondition]`, capped at `MAXIMUM_EVENT_CONDITIONS = 20` by `add_condition()`, which returns `bool` (`False` when already full, Requirement 1.7) instead of raising, so the dialog can disable the add control without a try/except.

The event type combo shows "Alla händelsetyper" first, then the types in the fixed order of Requirement 10.16, using a display-order tuple of existing type keys (for example `EVENT_TYPE_DISPLAY_ORDER` in `ui/swedish_locale.py`) that is used only to sort the combo, with unlisted types appended in their existing order, so the set of types still comes from `EVENT_TYPE_LABELS` and the order elsewhere is unchanged.

`EVENT_TYPE_DISPLAY_ORDER` / `ordered_event_type_items` in `ui/swedish_locale.py` is the single source for the event type display order and is used by both the filter combo and the event editor (Requirement 10.17).

### 3. `slaktbusken/model/filtering/evaluator.py` — `FilterEvaluator` and `EvaluationContext`

```python
class EvaluationContext:
    """Built once per FilterEvaluator.evaluate() call; never mutates ProjectData."""
    def __init__(self, data: ProjectData) -> None: ...

    def person_events(self, person_id: str) -> list[Event]: ...        # memoised, see below
    def place_descendants(self, place_id: str) -> set[str]: ...        # memoised per place_id
    def ancestors(self, person_id: str, parentage_types: frozenset[str]) -> set[str]: ...
    def descendants(self, person_id: str, parentage_types: frozenset[str]) -> set[str]: ...
    def biological_parents(self, person_id: str) -> set[str]: ...
    def children(self, person_id: str) -> set[str]: ...
    def partners(self, person_id: str) -> set[str]: ...
    def siblings(self, person_id: str) -> set[str]: ...             # shared parent of any type
    def biological_siblings(self, person_id: str) -> set[str]: ...  # shared biological parent on both sides
    def dna_profile_ids(self, person_id: str) -> set[str]: ...
    def dna_match_persons(self, person_id: str) -> set[str]: ...
    def research_index(self) -> ResearchIndex: ...
    def source_person_ids(self, source_id: str) -> set[str]: ...    # memoised, wraps compute_usage_stats


class FilterEvaluator:
    @staticmethod
    def evaluate(data: ProjectData, model: FilterModel) -> set[str]:
        """Returns the set of matching person ids. Pure; no Qt import."""
```

`EvaluationContext` is the "per-evaluation context" required by the task: it holds lazily-computed, memoised lookups (`person_events`, `place_descendants`, relationship traversal, DNA lookups) keyed by the id requested, so a traversal or hierarchy expansion needed by two different settings (for example the same selected place used by the Place_Filter and by an Event_Condition) is computed once per `evaluate()` call (Requirement 22.5), while two separate `evaluate()` calls never share state and never see stale data (Requirement 22.6 — correct even with unsaved changes, because a fresh context is built from the live `ProjectData` each time).

**Person_Events (OQ-8).** `person_events(person_id)` returns, in project order and deduplicated by event id (Requirement 11.11): every event listing the person as a participant (any role) plus every event in `event_ids` of families where the person is a partner. Built once per context as a single pass over `data.events` and `data.families` (same approach as `events_by_participant`/`families_by_partner` in `person_list_panel.py`), not per person, so the whole evaluation is O(events + families) for this part regardless of person count.

**Evaluation order.** `FilterEvaluator.evaluate` starts from the full person id set and narrows it by intersecting with the result of each active tab in turn (General → Events and Places → Relationships → DNA and Clusters → Research Cases), stopping early once the running set is empty. Each tab's own settings are independent AND conditions evaluated per person against the context — order within a tab does not change the result since AND is commutative, but evaluating cheap settings (string matches) before expensive ones (relationship traversal) first shrinks the candidate set for the later, costlier checks.

**General tab evaluation (`general_eval`, OQ-27).** All text matching on the General tab is a case-insensitive substring test on the stripped search text (Given names, Surname, Birth surname, Title, Occupation, Notes; Requirement 7.14). For Given names, `general_eval` first removes every `*` (the call name marker, tilltalsnamn) from the search text and from each stored `Name.given` value, then applies the substring test. If the search text is empty after removing `*` and whitespace, the setting places no restriction. `Torbjörn*` therefore behaves like `Torbjörn`. The old filter compared `*` literally and matched nothing; this is the one intended difference from `filter_persons` (Requirement 21.8).

**Source_Filter evaluation (Requirement 26).** `EventsPlacesSettings.source_id` is `Optional[str]`; `None` is neutral and a set id is one Active_Condition with key `events_places.source` and description `Källa: <title>` (title shortened to about 60 characters with "…", entry at most 100 characters; the full title goes to the Sidebar entry tooltip). `source_person_ids(source_id)` calls `services/source_stats.compute_usage_stats(source_id, events, residences).person_ids` once per evaluation (memoised per source id) and returns that set unchanged; the evaluator does not reimplement the usage computation. A source id that is not in `data.sources` yields the empty set, so no person matches. The Source_Filter is evaluated in the Events and Places step with the Place_Filter and the Event_Conditions. The description needs the title, so `active_conditions()` takes an optional name resolver (see section 7) and falls back to "(okänd källa)" when the resolver finds no source.

### 4. `slaktbusken/model/filtering/place_hierarchy.py` — `PlaceHierarchyIndex`

```python
class PlaceHierarchyIndex:
    def __init__(self, places: list[Place]) -> None: ...   # builds parent->children map once
    def descendants(self, place_id: str) -> set[str]: ...   # includes place_id itself; cycle-safe
```

Built once per `EvaluationContext`. `descendants()` does a BFS/DFS from `place_id` over the children map with a visited set, so a cycle in `parent_place_id` terminates and each place counts at most once (Requirement 9.9, 17.13-style guarantee applied to places). Memoised per `place_id` within the context since the Place_Filter and several Event_Conditions can all reference the same or different places in one evaluation.

### 5. `slaktbusken/model/filtering/relationship_traversal.py` — type-aware, start-inclusive traversal

**Decision: a separate traversal function, not an extended `LineageComputer`.**

`LineageComputer.get_ancestors`/`get_descendants` (used today only for the main-person diagram dots) follow every family regardless of `ParentChildLink.parentage_type` and exclude the starting person. The filter needs the opposite on both points: type-aware (OQ-14 — never follow `step`/`legal`/`unknown_donor`; optionally add `adoptive`/`foster` on top of `biological`) and inclusive of the start person (Requirement 17.4–17.5). OQ-14 asked to choose between "extend `LineageComputer` with options" and "write a separate traversal, keeping the default behavior." This design chooses the separate traversal:

- `LineageComputer`'s two call sites (the diagram's ancestor/descendant dots, computed once per main-person change in `PersonListPanel._compute_lineage_sets`) have no reason to become type-aware; adding parameters nobody passes, defaulted to the current all-types/exclude-start behavior, is a larger change to a stable, narrowly-used class than writing ~30 lines of new BFS that both call sites can later share if a real second use appears.
- The filter's traversal must be seeded from a *set* of allowed `parentage_type` values that changes per call (depending on the two checkboxes), and must include the start person before intersecting with other Active_Conditions (Requirement 17.11). Threading an "include_start: bool" and "parentage_types: frozenset[str]" through `LineageComputer` either changes its public signature (breaking its two existing call sites' simplicity) or adds optional parameters that are never exercised by the diagram, for no shared benefit.
- `graph_builder.build_relationship_graph` already exposes `parentage_type` per edge (including the OQ-12 "no explicit link" exclusion, since it only creates edges from explicit `ParentChildLink` rows) and is itself Qt-free and already used elsewhere (`merge_planner_person.py` imports from this layer's neighborhood). The new traversal is a thin BFS over `RelationshipGraph.get_edges`, filtering `edge_type in {"parent"|"child"}` and `parentage_type in allowed_types`, which naturally satisfies OQ-12 (biological-only by default) without re-deriving link data.

```python
def traverse(
    graph: RelationshipGraph,
    start: str,
    direction: str,            # "ancestors" | "descendants"
    parentage_types: frozenset[str],
) -> set[str]:
    """BFS from start following edge_type 'child' (ancestors) or 'parent'
    (descendants) restricted to parentage_types; includes start; visited-set
    cycle guard; terminates on pedigree collapse and circular data."""
```

`parentage_types` is `{"biological"}` by default, extended with `"adoptive"` and/or `"foster"` per the two independent checkboxes (Requirement 17.6–17.9). `RelationshipGraph` is built once per `EvaluationContext` (not per ancestor/descendant call), since `build_relationship_graph` is itself a single pass over `data.families`.

**Biological_Parents, Children, Partners, Siblings (Requirement 16)** are one-hop reads off the same `RelationshipGraph`, also computed through small helper functions in this module rather than `LineageComputer`, for the same reason: they need parentage-type filtering (Biological_Parents) or family/partner data (Children "any parentage type", Partners, Siblings) that `LineageComputer` does not expose and has no reason to. `siblings(person_id)` keeps its any-type meaning (a shared parent of any parentage type, excluding the person itself) and backs the Siblings options `"has"` and `"missing"`. A new `biological_siblings(person_id)` in `relationship_traversal.py` and `EvaluationContext` backs the option `"has_biological"`: it returns the other persons that share at least one parent with the person through `biological` `ParentChildLink` records on both sides (the shared parent is a Biological_Parent of both), counting full and half siblings and excluding the person itself. `relationships_eval.py` maps the Siblings keys `"all"`, `"has_biological"`, `"has"` and `"missing"` to the two lookups (Requirement 16.9, 16.13).

### 6. `slaktbusken/model/filtering/dna_match.py`

```python
def dna_match_person_ids(person_id: str, profiles: list[DnaProfile], matches: list[DnaMatch]) -> set[str]:
    """The selected person plus every person sharing a DnaMatch with any of
    their profiles, in either profile1_id/profile2_id position. Includes the
    selected person even with zero matches (Requirement 18.11)."""
```

This is a thin wrapper that reuses the resolution logic of `services/cluster_filter.get_dna_match_filtered_persons` (profile → match → other profile → person), adjusted to not exclude the selected person and to not require a pre-existing cluster list — `get_dna_match_filtered_persons` is cluster-scoped and excludes the person itself, which Requirement 18.6 and 18.11 do not want. Rather than bend that function's contract (which `DNA_Clusters_Tab`'s *existing*, unchanged cluster behavior still relies on verbatim), this design adds the new function alongside it in the same module, sharing the same profile/match model objects, and leaves `get_dna_match_filtered_persons` untouched.

### 7. Qt widgets — `slaktbusken/ui/dialogs/filter_dialog/`

The existing single-file `filter_dialog.py` becomes a package (Requirement 23.5: exactly one widget class per tab):

```
ui/dialogs/filter_dialog/
    __init__.py              # re-exports FilterDialog for existing import sites
    filter_dialog.py         # FilterDialog(QDialog) — tabs, sidebar, splitter, OK/Apply/Cancel
    general_tab.py           # GeneralTab(QWidget)
    events_places_tab.py     # EventsPlacesTab(QWidget), EventConditionRow(QWidget)
    relationships_tab.py     # RelationshipsTab(QWidget)
    dna_clusters_tab.py      # DnaClustersTab(QWidget)
    research_cases_tab.py    # ResearchCasesTab(QWidget)
    sidebar.py                # Sidebar(QWidget)
    widgets/
        place_selector.py     # FilterPlaceSelector(SearchComboBox)
        date_input.py          # FilterDateInput(QWidget) — line edit pair, ISO text
        source_selector.py     # FilterSourceSelector(SearchComboBox) — sources by title
```

**Source selector and Sidebar (Requirement 26).** `FilterSourceSelector` is a `SearchComboBox` listing the sources of the project by title with the placeholder "— Välj källa —"; `EventsPlacesTab` places it next to the Place_Filter. `FilterDialog.set_project_data` refreshes its list and keeps the stored `source_id`; an id without a source is shown as "(okänd källa)" without clearing it (Requirement 23.8 pattern). The name resolver used for Sidebar descriptions (persons, places and now sources) maps an id to its display text; for sources it returns the title. `Sidebar` entries carry an optional tooltip from `ActiveCondition` (new field `tooltip: str = ""`), set for the Source_Filter to the full title. `FilterDialog.set_applied_model(model)` (existing set-applied path used by `reset_filter_model`) sets both `_applied` and `_edited` to a clone of `model` and refreshes tabs and Sidebar, so a context action is visible in an open or later opened dialog.

Sidebar entries use a word-wrapping clickable label (not a `QPushButton`, which cannot wrap) and the Sidebar scroll area has no horizontal scroll bar, so long entries wrap and the remove button stays visible (Requirement 4.13).

`FilterPersonSelector` gets its display labels from the same helper as the standard person selectors (name with birth and death years taken from the events of the project), so that it never shows internal person ids (Requirements 17.16, 18.16).

`EventConditionRow` is a second class inside `events_places_tab.py` because it is a repeated sub-row of the one `EventsPlacesTab` widget, not a second tab; Requirement 23.5 constrains *tab logic* to one class per tab, which this satisfies (decided, confirmed by the user; `EventsPlacesTab` is the only class implementing that tab's logic; `EventConditionRow` is a dumb, stateless row view it owns).

**`FilterDialog`** holds two `FilterModel` instances, `_edited` and `_applied`, plus `_display_applied` methods:

```python
class FilterDialog(QDialog):
    filter_applied = Signal(FilterModel)   # replaces the old Signal(FilterCriteria)

    def __init__(self, parent=None): ...
    def set_project_data(self, data: ProjectData) -> None: ...   # refreshes selector lists (OQ-17)
    def _on_ok(self) -> None: ...     # copy edited->applied, emit, close
    def _on_apply(self) -> None: ...  # copy edited->applied, emit, stay open
    def _on_cancel(self) -> None: ...  # edited = applied.clone(), close
    def closeEvent(self, event) -> None: ...  # behaves as Cancel (Req 6.6)
```

No tab ever reads or writes `_applied` directly; only `FilterDialog._on_ok`/`_on_apply`/`_on_cancel` touch it, which is what makes Requirement 6.1–6.2 ("editing never changes what `PersonListPanel` sees until OK/Apply") structural rather than a discipline to remember.

**Validation on OK/Apply (Requirement 12.11, 12.12).** Each `EventCondition`'s date fields are parsed and range-checked (from ≤ to) by `FilterDateInput` before `_on_ok`/`_on_apply` proceed; a failure shows a `QMessageBox` naming the condition/field, keeps the dialog open, and leaves `_applied` and `_edited` both unchanged (the edit that caused the error stays visible for correction, per Requirement 6.15's "leave Applied_State, Edited_State and displayed list unchanged" — here extended to validation failures the same way, since an unvalidated edited value must not silently become applied).

### 8. `PersonListPanel` integration

```python
def apply_filter_model(self, model: FilterModel) -> None:
    """Replaces apply_filter(FilterCriteria). Evaluates once, updates the
    filtered-view person-id set, switches to filtered view if needed."""

def _recompute_filtered_ids(self) -> set[str]:
    data = self._app.project_service.data
    return FilterEvaluator.evaluate(data, self._applied_filter_model)
```

`_filtered_list` becomes derived from `_recompute_filtered_ids()` intersected with `_display_list` (to keep existing sort/display columns), instead of being produced by `filter_persons`. `refresh()` (called on every project-data change, Requirement 20.9) re-evaluates through the same path when the filtered view is showing, satisfying Requirement 22.2 (exactly one evaluation per data-change event).

**Context actions (OQ-16, Resolved).** `PersonListPanel.apply_filter_model(model)` is the one entry point used by `app.py` and by the dialog's `filter_applied` signal. It stores a clone as `_applied_filter_model`, evaluates once, switches to the filtered view, updates the button text and the counter, and tells the dialog through `set_applied_model`. `app.py` `_handle_filter_dna_matches(person_id)` returns with the existing message "Personen har inga DNA-profiler registrerade." and no change when the person has no `DnaProfile`; otherwise it builds `FilterModel()` with `dna_clusters.dna_match_person_id = person_id`, calls `apply_filter_model`, and selects the person as today. `_filter_persons_by_source(source_id)` builds `FilterModel()` with `events_places.source_id = source_id` and calls `apply_filter_model`. Both replace the whole Applied_State, so "Visa alla" and "Visa filtrerade" behave as for every filter and the project-open reset (`reset_filter_model`) clears them. `apply_person_id_filter` and `apply_dna_match_filter` are removed from `PersonListPanel`; the implementation checks for any remaining caller with a search and migrates or deletes it, and no filter on a fixed person-id set outside `FilterModel` remains. The indicator (Requirement 20.2) therefore covers these actions as well.

**Filter-active indicator (Requirement 20.2, OQ-19).** `_filter_button.setText("Filter... ✓")` (a trailing checkmark; decided, confirmed by the user, over bold styling because `setText` round-trips through tests trivially and does not depend on stylesheet cascading) when `_applied_filter_model.total_count() > 0`, else `"Filter..."`.

**Filter reset on project open, create and close (Requirement 20.13, 20.14, OQ-28).** `PersonListPanel.reset_filter_model()` replaces `_applied_filter_model` with a neutral `FilterModel`, resets the dialog's applied and edited state to the same neutral state (the dialog is told through its existing set-applied path, so tabs and Sidebar show the Neutral_State), switches to the all-persons list so that every person is shown, and updates the filter button text and the person counter. The main window calls it from the project open, create (new project) and close paths, including when a project is loaded over an open project. `refresh()` after ordinary edits does not call it and keeps the applied filter. This supersedes any earlier note that no reset happens when a new project is loaded over an open one; no such note remains in this document.

## Data Models

```mermaid
classDiagram
    class FilterModel {
        +GeneralSettings general
        +EventsPlacesSettings events_places
        +RelationshipSettings relationships
        +DnaClusterSettings dna_clusters
        +ResearchSettings research
        +tab_count(tab) int
        +total_count() int
        +active_conditions() list~ActiveCondition~
        +clone() FilterModel
    }
    class GeneralSettings {
        +str given
        +str surname
        +str birth_surname
        +str gender
        +str title
        +str occupation
        +str notes
    }
    class EventsPlacesSettings {
        +Optional~str~ place_id
        +Optional~str~ source_id
        +list~EventCondition~ conditions
        +add_condition() bool
        +remove_condition(index)
    }
    class EventCondition {
        +str condition_type
        +str event_type
        +Optional~str~ date_from
        +Optional~str~ date_to
        +str place_option
        +Optional~str~ place_id
        +str source_option
        +str cause_of_death_option
        +str cause_of_death_text
    }
    class RelationshipSettings {
        +str biological_parents
        +str children
        +str partners
        +str siblings
        +PersonRelationFilter ancestor_filter
        +PersonRelationFilter descendant_filter
    }
    class PersonRelationFilter {
        +Optional~str~ person_id
        +bool include_adoptive
        +bool include_foster
    }
    class DnaClusterSettings {
        +str profile_existence
        +Optional~str~ dna_match_person_id
        +str cluster_name
    }
    class ResearchSettings {
        +str cases
        +str status
        +str actions
    }
    FilterModel --> GeneralSettings
    FilterModel --> EventsPlacesSettings
    FilterModel --> RelationshipSettings
    FilterModel --> DnaClusterSettings
    FilterModel --> ResearchSettings
    EventsPlacesSettings --> "0..20" EventCondition
    RelationshipSettings --> "2" PersonRelationFilter
```

**Persisted settings addition** (`AppSettings`, OQ-18): a new field reusing the pattern of `comparison_window_state` rather than overloading it (the two states are shaped differently and keeping them in separate dicts avoids one feature's deserialisation bug corrupting the other's data):

```python
@dataclass
class AppSettings:
    ...
    filter_dialog_state: dict[str, dict] = field(default_factory=dict)
    #  keyed by geometry_key(widget) == "FilterDialog"; value: {"splitter_sizes": [int, int]}
```

`_serialize`/`_deserialize` in `app_settings_io.py` get matching `filter_dialog_state` handling, validated the same way `_deserialize_comparison_window_state` is (drop anything that is not `dict[str, dict]`; the window itself validates `splitter_sizes` on restore and falls back to the default split silently, per Requirement 3.8).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Neutral state has zero counts, active settings have nonzero counts

*For any* default-constructed `FilterModel`, `total_count()` is 0 and `active_conditions()` is empty; *for any* `FilterModel` where at least one field has been set away from its Neutral_State, `active_conditions()` is non-empty and contains an entry whose `tab` matches that field's tab.

**Validates: Requirements 1.2, 1.4, 1.5**

### Property 2: Total_Count is the sum of Tab_Counts

*For any* `FilterModel` state reachable by applying a finite sequence of field mutations (including adding/removing Event_Conditions), `total_count() == sum(tab_count(t) for t in ("general", "events_places", "relationships", "dna_clusters", "research"))`, and `tab_count(t) == len([c for c in active_conditions() if c.tab == t])`.

**Validates: Requirements 1.4, 1.5**

### Property 3: Resetting one Active_Condition changes only that condition

*For any* `FilterModel` state with at least one Active_Condition, calling `.reset` on any one `ActiveCondition` from `active_conditions()` yields a model equal to the original in every field except the one(s) owned by that condition, and the reset field is restored to its Neutral_State. Removing an `EventCondition` entry removes exactly that entry and leaves every other entry's fields unchanged (by index identity before removal).

**Validates: Requirements 1.3, 5.5, 5.6, 5.7**

### Property 4: Clearing all conditions returns to the Neutral_State

*For any* `FilterModel` state, calling `reset_all()` yields `total_count() == 0`, `active_conditions() == []`, and an empty `events_places.conditions` list.

**Validates: Requirements 4.12, 5.8**

### Property 5: Event_Condition list never exceeds the maximum, and a rejected add changes nothing

*For any* sequence of `add_condition()` calls on an initially empty `EventsPlacesSettings`, the list length never exceeds `Maximum_Event_Conditions` (20); the call that would be the 21st returns `False` and leaves the list's length and every existing entry's field values unchanged.

**Validates: Requirements 1.6, 1.7, 10.1, 10.2**

### Property 6: Sidebar entries mirror Active_Conditions and stay within length

*For any* `FilterModel` state, the Sidebar's displayed entry count equals `total_count()`, no displayed entry corresponds to a Neutral_State setting, and every entry's description is at most 100 characters.

**Validates: Requirements 4.2, 4.3, 4.4**

### Property 7: Splitter width-split round-trips through save and restore

*For any* of at least 100 generated valid width-split values, `restore(save(x)) == x`; *for any* missing, non-numeric, or out-of-bounds stored value, restoring falls back to the design's default split without raising.

**Validates: Requirements 3.7, 3.8, 25.10**

### Property 8: Edited/Applied separation across OK, Apply and Cancel

*For any* sequence of edits interleaved with OK, Apply and Cancel actions on a pure (Qt-free) model of the Edited/Applied pair, the Applied_State after the sequence equals the Edited_State as it stood at the most recent OK or Apply, and after a Cancel the Edited_State equals the Applied_State; an edit made after the most recent OK/Apply and discarded by a later Cancel never appears in the Applied_State.

**Validates: Requirements 6.1, 6.3, 6.4, 6.5, 6.7, 6.9**

### Property 9: General tab name and gender matching

*For any* person with generated Name records and a generated `sex` value, and *for any* Given_names/Surname/Birth_surname search text, the evaluator includes the person if and only if the corresponding Name-record condition of Requirement 7 holds (case-insensitive substring, with `*` removed from both the Given names search text and the stored given names, so a search text of only `*` and whitespace restricts nothing and `X*` equals `X`; birth-type-only for Birth surname; independent Name records for Given names vs Surname; the same partial matching for Title, Occupation and Notes); and for any gender setting other than All, the person is included if and only if its `sex` (or its OQ-21 Unknown fallback) equals the mapped value.

**Validates: Requirements 7.2, 7.3, 7.4, 7.6, 7.8, 7.9, 7.10, 7.11, 7.12, 7.13, 7.14**

### Property 10: Title, Occupation and Notes are case-insensitive substrings on the person field only

*For any* person with generated `title`, `occupation` and `notes` values, and *for any* non-blank search text in each field, the evaluator includes the person if and only if the search text is a case-insensitive substring of that exact field (never of an event, source, research case or other entity's notes); a blank or whitespace-only field value excludes the person when the corresponding search text is non-blank.

**Validates: Requirements 8.2, 8.4, 8.5, 8.6, 8.7**

### Property 11: Place_Filter matches the selected place and all its descendants, cycle-safe

*For any* generated place hierarchy (including one containing a cycle in `parent_place_id`) and *for any* selected place id, the evaluator includes a person if and only if at least one of that person's Person_Events has a place id equal to the selected id or to a place reachable from it through `parent_place_id` at any depth; the descendant computation terminates and visits each place at most once regardless of cycles.

**Validates: Requirements 9.5, 9.7, 9.9, 9.10**

### Property 12: Event_Condition requirements are satisfied by one single event

*For any* person with a generated list of events (varying type, date, place, citations and cause of death) and *for any* `EventCondition` with Condition_Type Has, the evaluator includes the person if and only if at least one single event simultaneously satisfies the event type, date range, place, source and cause-of-death requirements; satisfying different requirements through different events of the person never counts as a match. For Condition_Type Missing, the person is included if and only if zero Person_Events of the selected type exist (zero overall for All_Event_Types). For Condition_Type Multiple, the person is included if and only if two or more distinct (by event id) Person_Events of the selected type exist (of any one type, for All_Event_Types); multiple source citations on one event never make it count twice.

**Validates: Requirements 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.11**

### Property 13: Several active Event_Conditions combine by AND, independently satisfiable

*For any* person with a generated event list and *for any* set of 2 or more `EventCondition` entries, the evaluator includes the person if and only if every one of the conditions is independently satisfied by some event of the person, where different conditions may be satisfied by different events.

**Validates: Requirements 11.10**

### Property 14: Date range matching follows the overlap rule over Date_Bounds

*For any* generated `DateValue` (covering every qualifier, precision and calendar) and *for any* optional from/to filter bound, an event is included by the date part of an `EventCondition` if and only if its `date_bounds()` overlap the filter span under the inclusive-both-ends overlap rule (treating an open filter side as unbounded and an open event bound as extending past every filter bound); a missing date or an unknown `Date_Bounds` is excluded whenever at least one filter bound is set, and a year/month-precision bound expands to the first/last day of that year or month.

**Validates: Requirements 12.2, 12.3, 12.4, 12.5, 12.7, 12.8, 12.9, 12.10, 12.14, 12.15**

### Property 15: Event place option matches Empty/Has/Missing/Specific consistently with descendants

*For any* generated event with a possibly-missing or dangling place id, and *for any* `Place_Option` (Empty, Has place, Missing place, Specific place with a generated selected place and hierarchy), the event passes the place part of the `EventCondition` if and only if: Empty always passes; Has place passes iff the event's place id is set (including a dangling id); Missing place passes iff the event's place id is unset; Specific place passes iff the event's place id equals the selected id or a descendant of it (and never passes for a dangling id).

**Validates: Requirements 13.3, 13.4, 13.5, 13.6, 13.7, 13.8, 13.11**

### Property 16: Event source option matches event_citations() across all four contexts

*For any* generated event with citations distributed arbitrarily across its event, date, place and from-place `source_refs` (including citations referencing a nonexistent source id), Has source passes if and only if `event_citations()` returns at least one citation for that event, and Missing source passes if and only if it returns zero; the All option always passes.

**Validates: Requirements 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8**

### Property 17: Cause of death is evaluated on the same death event as the rest of the condition

*For any* person with a generated list of death events (some with a cause, some without, some matching other sub-requirements and some not), the cause-of-death part of an `EventCondition` (Has/Missing/Specific) passes for the person if and only if the same single death event that satisfies the condition's other requirements also satisfies the cause-of-death requirement (trimmed, case-insensitive substring for Specific); a person with no death event never matches a non-All cause-of-death option.

**Validates: Requirements 15.4, 15.5, 15.6, 15.7, 15.9, 15.10**

### Property 18: Biological_Parents, Children, Partners and Siblings reflect the relationship graph

*For any* generated set of `Family`/`FamilyPartner`/`ParentChildLink` records (including links with `parentage_type` other than `biological`, links with `parent_id = None`, and families with more than two partners), the Biological_Parents option (Has both/Missing exactly one/Missing at least one/Missing both) matches the count of distinct persons reached by explicit `biological` links to the person, ignoring `None` parent ids and non-biological types; Children/Partners Has/Missing and the Siblings options match the direct graph-derived definition of Requirement 16 (Children via any parentage type, Partners via shared-family partnership; Siblings Has biological, adoptive and/or foster via a shared parent of any type, Siblings Has biological via a shared parent that is linked by a `biological` `ParentChildLink` to both the person and the sibling, Siblings Missing as no sibling of any kind; the person itself is always excluded). The generated graphs include a shared parent that is biological for one side and adoptive or foster for the other, which the any-type option includes and Has biological excludes.

**Validates: Requirements 16.2, 16.3, 16.4, 16.5, 16.7, 16.8, 16.9, 16.12, 16.13**

### Property 19: Ancestor/Descendant traversal is type-aware, start-inclusive, deduplicated and cycle-safe

*For any* generated family graph (including pedigree collapse, multiple paths to the same person, and a cycle) and *for any* combination of the two independent checkboxes, selecting a person in the Ancestor_Filter or Descendant_Filter includes exactly the selected person plus every person reachable by the corresponding direction restricted to the allowed parentage types (biological always; adoptive/foster added independently per checkbox); each person appears at most once in the result, and the traversal terminates even when the graph contains a cycle.

**Validates: Requirements 17.4, 17.5, 17.6, 17.7, 17.8, 17.9, 17.12, 17.13**

### Property 20: DNA_Match_Filter includes the selected person and every DNA-matched person exactly once

*For any* generated set of `DnaProfile` and `DnaMatch` records (including a person with several profiles, matches recorded with the selected person's profile in either `profile1_id` or `profile2_id`, and a selected person with zero matches), the DNA_Match_Filter's result equals exactly the selected person's id unioned with every other person id reachable through at least one `DnaMatch` linking one of their profiles to one of the selected person's profiles, with no id repeated regardless of how many profiles or matches connect them.

**Validates: Requirements 18.6, 18.7, 18.8, 18.9, 18.11**

### Property 21: Research case selector combinations agree with the existing oracle

*For any* of the 36 combinations of the Cases, Status and Actions selector values and *for any* generated set of research cases and actions linked to a person, the new evaluator's inclusion decision for that person equals `person_matches_research_filter`'s decision for the same criteria and the same data.

**Validates: Requirements 19.2, 19.3, 19.4, 19.10**

### Property 22: Preserved General-tab fields agree with the previous filter

*For any* generated person and *for any* Title, Given names, Surname and Occupation search text, the new evaluator's inclusion decision agrees with the existing `filter_persons`' decision for the same fields and the same input, for every case not explicitly changed by Requirements 10 and OQ-3/OQ-4. The one further exception is a Given names search text or stored given name containing `*` (OQ-27, Requirement 21.8): the generator either excludes `*` from these texts or compares against the oracle after removing `*` from both sides.

**Validates: Requirements 21.1, 21.2**

### Property 23: Repeated references to the same place or relationship are computed once per evaluation

*For any* `FilterModel` referencing the same place id or the same person id for a traversal in more than one setting within a single evaluation (for example the same place used by the Place_Filter and by two Event_Conditions), an `EvaluationContext` instrumented to count calls to its underlying place-descendant and relationship-traversal functions records at most one computation per distinct (function, key) pair for that evaluation, regardless of how many settings reference that key.

**Validates: Requirements 22.5**

### Property 24: Memoised evaluation matches a naive, non-memoised evaluation, including on unsaved data

*For any* `ProjectData` (optionally mutated in place to simulate unsaved edits) and *for any* `FilterModel`, the result of `FilterEvaluator.evaluate()` using the memoised `EvaluationContext` equals the result produced by re-deriving every lookup from scratch for each access, on the same data.

**Validates: Requirements 22.6**

### Property 25: Evaluation never mutates Project_Data

*For any* `ProjectData` and *for any* `FilterModel`, calling `FilterEvaluator.evaluate()` leaves every field of `ProjectData` deep-equal to its value before the call.

**Validates: Requirements 23.1, 23.2**

### Property 26: A dangling person or place reference evaluates without error

*For any* `FilterModel` holding a person id or place id that does not exist in a given `ProjectData` (Ancestor_Filter, Descendant_Filter, DNA_Match_Filter person; Place_Filter or Event_Condition place), `FilterEvaluator.evaluate()` raises no exception, returns a well-defined (possibly empty) person set, and the condition is still reported by `active_conditions()` as active.

**Validates: Requirements 9.11, 17.15, 23.8**

### Property 27: Source_Filter equals the usage statistics person ids

*For any* `ProjectData` and *for any* source id, the evaluation of a `FilterModel` whose only Active_Condition is the Source_Filter returns exactly `compute_usage_stats(source_id, events, residences).person_ids`, and returns the empty set when the source id does not exist; `compute_usage_stats` is called at most once per evaluation for that id.

**Validates: Requirements 26.2, 26.3, 26.4, 22.5**

## Property Reflection

Property 27 (added for the Source_Filter) is an oracle-equivalence property against `compute_usage_stats` and covers a failure mode no other property covers.


Reviewing the 26 properties above for redundancy:

- Properties 1 and 2 are kept separate: Property 1 is about the zero/nonzero boundary of counts (Neutral_State classification), Property 2 is about the arithmetic relationship between Tab_Count and Total_Count once some settings are active. Property 2 does not subsume Property 1 because an all-zero model is a degenerate case Property 2's "sum" still holds for trivially, but the *boundary condition* (does setting one field flip `active_conditions()` from empty to non-empty) is a distinct claim worth its own property to catch Neutral_State sentinel bugs (e.g. an enum whose "neutral" value is also a legitimate selectable value).
- Property 3 (reset one condition changes only that condition) and Property 4 (clear all resets everything) look similar but are not combinable into one property: Property 3 is a "change exactly one thing, leave the rest untouched" invariant (a frame condition), while Property 4 is a "drive the whole state to a fixed point" invariant. Merging them would either weaken Property 3's "only that one field changed" guarantee or force Property 4 to be expressed as "reset every active condition one at a time," which is a valid alternative implementation of `reset_all` but not what the requirement (one atomic Clear_all action, Requirement 5.8) actually specifies.
- Property 5 (Event_Condition cap) initially overlapped with Properties 1/2 (it also affects Tab_Count), but the capacity/rejection behavior is a distinct sequence-dependent invariant (order of adds matters for *when* rejection starts) that counts/resets properties do not exercise, so it is kept separate.
- Property 6 (Sidebar mirrors Active_Conditions) is intentionally a thin wrapper around Properties 1-5 restated from the Sidebar's observable surface (count, entries, truncation) rather than the model's internal fields; it is kept because the Sidebar is a second, UI-facing consumer of `active_conditions()` and a description-length regression would not be caught by Properties 1-5 alone.
- Property 9 originally considered three separate properties (given names, surname, gender) but is merged into one, since all three are instances of the same "search text matches a Name/sex field" shape and a single property with multiple generated axes (text per field + gender) gives equivalent coverage with less duplication, matching the merge guidance for properties that only differ by which field is checked.
- Properties 12 and 13 are kept separate even though both are about Event_Conditions: Property 12 is the *single-condition, same-event* conjunction rule; Property 13 is the *cross-condition* AND combination rule (different conditions may use different events). These are genuinely different claims — collapsing them would hide a bug where same-event matching accidentally leaked across conditions.
- Property 14 (date overlap) and Property 15 (place option) and Property 16 (source option) are kept separate per EventCondition sub-field despite all three being "one sub-requirement of an EventCondition," because each has materially different edge cases (open bounds and calendar/qualifier combinatorics for dates; dangling ids and the three-or-four-way enum for place; the four-context citation lookup for source) that would be obscured in one combined property and are each independently required by their own acceptance criteria (Requirements 12, 13, 14).
- Property 17 (cause of death, same-event) is a specialization of Property 12's "same event" rule restricted to death events and the cause-of-death sub-field; it is kept separate rather than folded into Property 12 because Requirement 15's same-event rule was a distinct, explicitly resolved open question (OQ-26) and deserves its own regression guard independent of changes to the general same-event logic.
- Property 18 (Biological_Parents/Children/Partners/Siblings) considered splitting into four properties (one per relationship kind) but is kept as one property with four sub-clauses, since all four share the same underlying generated family-graph fixture and the same "derive from the graph, ignore excluded link types" shape; splitting would multiply fixture-generation code without adding distinct failure-mode coverage.
- Property 19 (ancestor/descendant traversal) and Property 18 look related (both read the relationship graph) but are not merged: Property 18 is a one-hop read, Property 19 is a transitive, cycle-safe, start-inclusive BFS with two independent toggles — a fundamentally different traversal shape and the one most at risk of infinite loops, so it keeps its own property.
- Property 20 (DNA match) is structurally similar to Property 19 (reachability from a selected person) but operates over a completely different data model (`DnaProfile`/`DnaMatch` instead of `Family`/`ParentChildLink`) with different edge cases (either profile-id slot, multiple profiles per person), so it is not merged.
- Property 21 (research case oracle equivalence) and Property 22 (preserved General-tab oracle equivalence) are both "agree with an existing function" properties but target disjoint requirement families (Research Cases tab vs. General tab) and disjoint oracle functions, so they remain separate rather than becoming one parametrised-by-oracle property, which would obscure which legacy behavior broke on a failure.
- Properties 23 and 24 both concern the `EvaluationContext` memoisation but test different things: Property 23 counts *how many times* the underlying computation runs (a performance/call-count property), Property 24 checks *correctness* of the memoised result against a non-memoised baseline (a result-equivalence property). A single property cannot express both a call-count bound and a result equality without conflating performance and correctness concerns that the requirements (22.5 vs 22.6) also state separately.
- Property 25 (purity) and Property 26 (dangling-reference robustness) are both "evaluate() given X ⇒ well-behaved" properties but differ in what "well-behaved" means (data unchanged vs. no exception raised); both are cheap to run across the same generated fixtures and catch unrelated bug classes (a mutation bug vs. a `KeyError`/`None`-dereference bug), so both are retained.

No properties were removed as a result of this reflection; the review confirmed each of the 26 covers a distinct failure mode not already covered by another property's generated-input space.

## Error Handling

| Situation | Handling |
|---|---|
| From date later than to date in an `EventCondition` (Req 12.11) | `FilterDialog._on_ok`/`_on_apply` validates every condition before copying Edited→Applied; on failure shows a `QMessageBox` naming the condition (by its position/event type) and the problem, keeps the dialog open, and makes no change to `_edited` or `_applied`. |
| Unreadable date text in a date field (Req 12.12) | Same validation path; `FilterDateInput` reports unparsable text distinctly from a bad range so the message names the field. |
| Selected person/place no longer exists in `ProjectData` (Req 9.11, 17.15, 18.?, 23.8, OQ-17) | `EvaluationContext` methods return an empty set for an unresolvable id instead of raising; the condition stays in `active_conditions()` (Property 26); the owning tab widget shows the stored id resolved through a "(saknad person)"/"(okänd plats)" label (mirroring `EventEditor._select_place`'s stand-in-entry pattern) instead of silently clearing the selection, so the user's choice is not lost and can be fixed or removed via the Sidebar. |
| `FilterEvaluator.evaluate()` raises an unexpected exception during Apply/OK (Req 6.15) | The call is wrapped at the `FilterDialog`/`PersonListPanel` boundary; on exception, the dialog stays open, shows a generic "Filtret kunde inte tillämpas." message, and `_applied`, `_edited` and the displayed list are all left at their pre-call values (nothing is copied before the evaluation that would validate the result has run). |
| No `ResearchIndex` available (Req 19.10) | `EvaluationContext.research_index()` returns `None`-safe behavior identical to today's `person_matches_research_filter(..., research_index=None)`: every person has zero cases. |
| Place hierarchy contains a cycle (Req 9.9) | `PlaceHierarchyIndex.descendants()` uses a visited set; a cycle simply stops expansion at the already-visited place instead of raising or looping forever. |
| Family/relationship graph contains a cycle or pedigree collapse (Req 17.13) | `traverse()` uses a visited set seeded with the start person; a cycle stops expansion the same way, and pedigree collapse (multiple paths to one ancestor) still visits that ancestor once. |
| Citation refers to a nonexistent source id (Req 14.8) | `event_citations()` is unchanged and already counts the citation regardless of whether the source id resolves; the evaluator does not re-validate source ids. |
| Project data changes while the Filter_Dialog is open with unapplied edits (OQ-17) | `set_project_data()` refreshes the Place/Person selector option lists on `showEvent`, without touching `_edited`'s selected ids, which may now be dangling (handled as above). |
| Saving the project while a filter is active (Req 23.3) | No serializer change is made; `FilterModel`/`AppSettings.filter_dialog_state` are never written into the project file, only into `app_settings.json`. |

## Testing Strategy

### Unit and integration tests (examples, edge cases, Qt widgets)

- `FilterDialog` layout: five tabs in order, Sidebar outside tab content, Cancel/Apply/OK buttons present, minimum size 640×480, scrollable tab content and independently scrollable Sidebar, opens on the General tab, tab label format `"Events and Places (3)"` vs. no count when zero.
- Sidebar interaction: clicking an entry switches tab and focuses the field within 200 ms (fake-clock or signal-based assertion); clicking an entry whose condition has since been removed removes it from the Sidebar without changing the shown tab.
- Filter reset (Requirement 20.13, 20.14): after an applied filter, opening, creating and closing a project (and loading one over an open project) each leave a neutral Applied_State and Edited_State, all persons shown and the button without the indicator; an ordinary edit followed by `refresh()` keeps the filter. Asterisk examples (Requirement 7.13): `Torbjörn*` equals `Torbjörn`, `*` alone restricts nothing.
- Window geometry/splitter persistence: restore-on-show, record-on-hide, record-on-cancel, fallback to default split on missing/invalid stored value (the fallback *behavior* here is example-based; the round-trip *value* correctness is Property 7).
- Apply/Cancel wiring on the real `QDialog`: OK closes and emits; Apply emits and stays open; Cancel discards and closes; the window-close button behaves as Cancel; evaluating zero times while editing (call-count spy on `FilterEvaluator.evaluate`).
- Research Cases tab Qt behavior: disabling/enabling Status and Actions and the tooltip when Cases = "Saknar forskningsärenden" (`TestDialog`-style tests, following the existing `test_research_filter.py::TestDialog` pattern).
- Main window integration: `"Filter..."` vs. `"Filter... ✓"` button text, person counter format unchanged, toggle button text unchanged, existing `apply_person_id_filter`/`apply_dna_match_filter` behavior unchanged alongside an applied `FilterModel`.
- `PersonSearchWidget`/`FilterPlaceSelector` reuse: the Place_Selector and person selectors behave unchanged in the event editor, residence editor and residents dialog after extraction/reuse (regression tests on those editors, not just the new filter).
- Error-path examples: invalid date range on Apply, unreadable date text, evaluator exception on Apply (Req 6.15), each asserting the dialog stays open and state is unchanged.
- Siblings options (Requirement 16.6, 16.9, 16.13): the Siblings combo shows Alla, Har biologiska, Har biologiska, adoptiv och/eller foster and Saknar with keys `all`, `has_biological`, `has`, `missing`, while Children and Partners keep Alla, Har and Saknar; the Sidebar entry shows the selected Siblings label; unit examples for a full sibling, a half-sibling, a shared adoptive or foster parent (only the any-type option includes the person), a person without siblings and the person itself excluded; one integration test through the dialog applies Har biologiska and checks the person list.
- Performance/timing (Req 22.10, 22.11; see "Performance test time limit" below).

### Property-based tests (Hypothesis, ≥100 examples each)

Each property in "Correctness Properties" above is implemented as exactly one Hypothesis test over the pure `model/filtering/` package (no `QApplication` needed), tagged:

**Feature: extend-filter, Property N: <property text>**

Generators reuse the project's existing strategies where they exist (`DateValue` qualifier/precision/calendar generators already used in `date_semantics`-adjacent tests, the `person_with_known_name`/`filter_criteria_strategy`-style composites in `test_person_list_filter.py`) and add new composites for `Family`/`ParentChildLink` graphs (with injected cycles and `parent_id=None` links), `Place` hierarchies (with injected cycles), and `DnaProfile`/`DnaMatch` sets with multi-profile persons.

Oracle-equivalence properties (21, 22) call the existing `person_matches_research_filter` and (for the explicitly preserved fields only) the existing `filter_persons` as reference implementations, exactly as `tests/test_ui/test_person_list_filter.py` already does for today's filter.

### Performance test (Req 22.10, 22.11)

**Dataset:** generated via `tests/benchmarks/synthetic_project.generate_project`, sized at 3,500 persons / ~16,600 events (the figure already recorded as a measured case in `build_person_display_list`'s comment and confirmed in OQ-23), run with a `FilterModel` holding 3 Event_Conditions (one Has with a date range, one Missing, one Multiple), one active Ancestor_Filter and one active Descendant_Filter rooted at a generated mid-tree person (Req 22.10).

**Measurement before adding any optimisation (Req 22.7):** running the evaluator as specified above (no caching beyond the per-evaluation `EvaluationContext`, no persistent index) on the synthetic dataset on the development machine completed in well under 100 ms (a comparable pass computing event-condition matching, citation checks and a bounded ancestor/descendant BFS over this dataset measured at 15–30 ms combined in exploratory timing during this design — see the measured figures: index build 15 ms, three combined event conditions 26 ms, ancestor/descendant traversal under 1 ms). Full-project person-list rebuild for a similarly sized project is independently measured at under 3 s in the existing `test_person_list_performance.py`, which performs substantially more per-person work (building every display column) than filter evaluation alone.

**Time limit set by this design: 1,000 ms (1 second).** This gives roughly 30× headroom over the measured combined cost on the 2025 development machine, enough to absorb slower CI hardware and the additional relationship-graph construction this feature adds, while still being tight enough to catch an accidentally-quadratic implementation (for example, re-scanning all events per person per Event_Condition instead of using `person_events()`'s one-pass index) long before it would be noticeable interactively. The test records the measured time in milliseconds and fails if it exceeds 1,000 ms (Req 22.11), and must not weaken or remove any existing test to pass (Req 22.9).

### Existing tests that must change

Per Requirement 21.6, a test may change only where OQ-3 or OQ-4 (both Resolved) explicitly allows the underlying behavior to change. The following existing tests are affected:

| Test | File | Reason | Deciding OQ |
|---|---|---|---|
| `test_filter_persons_matches_all_criteria`, `test_empty_filter_returns_all`, `test_filter_result_is_subset`, `test_title_filter_is_case_insensitive`, `test_event_type_filter`, `test_year_in_range_consistency` | `tests/test_ui/test_person_list_filter.py` | `FilterCriteria`/`filter_persons`/`_year_in_range` are removed (event type checkboxes and the three year ranges are replaced by Event_Conditions); these tests are rewritten against `FilterModel`/`FilterEvaluator`, with the title-filter case-insensitivity test ported as part of Property 22's oracle-equivalence coverage instead of standing alone. | OQ-3 |
| `test_parish_filter_includes_sub_place_events`, `test_person_parish_filter_through_event_hierarchy`, `get_parish_place_ids`/`get_person_parish_names`-based assertions | `tests/test_ui/test_person_list_filter.py` | The parish-name-equality, participant-only, `church`/`cemetery`-special-cased behavior is replaced by the id-based Place_Filter over the full place hierarchy; these tests are replaced by Property 11's hierarchy-and-cycle coverage and example tests asserting the new id-based semantics (including that migrated `socken` places are now found, which the old parish filter could not do). | OQ-4 |
| `TestDialog::test_selection_reaches_criteria_and_clear_resets`, `TestDialog::test_none_disables_and_resets_the_dependent_filters` | `tests/test_ui/test_research_filter.py` | These construct a `FilterDialog()` and read `dialog._research_existence_combo`/`._on_apply()`/`received[-1].research_existence` directly; the dialog becomes a package with a `ResearchCasesTab` owning these combos and `filter_applied` now carries a `FilterModel`, so the tests are updated to the new widget path and signal payload shape. The underlying behavior under test (existence/status/action combinations, the "Saknar forskningsärenden" disable/tooltip rule) is unchanged and re-verified by Property 21 plus an updated `TestDialog`. | OQ-3 (dialog restructuring is part of the same replacement) |
| `_run()` helper's `filter_persons(display, FilterCriteria(**criteria), None, index)` call in `tests/test_ui/test_research_filter.py` | same file | `FilterCriteria`/`filter_persons` removed per Req 21.7; helper is rewritten to build a `FilterModel` with only `research` fields set and call `FilterEvaluator.evaluate`, which per Property 21 must still produce the same person-id sets for all 36 combinations exercised by `TestExistence`/`TestStatus`/`TestActions`/`TestSameCaseRule`/`TestOtherFilters`. | OQ-3 |
| `FilterCriteria`/`filter_persons` imports and uses in `tests/test_ui/test_personlista_enhancements_properties.py` (given/surname/cluster property tests) | `tests/test_ui/test_personlista_enhancements_properties.py` | Same API removal; the given-name, surname and cluster-substring properties are preserved in behavior (General tab text fields and the unchanged Cluster_Filter) and re-expressed against `FilterModel`/`FilterEvaluator` as part of Properties 9 and the Cluster_Filter's untouched `cluster_filter.py` coverage. | OQ-3 |
| `FilterDialog()` construction and `filter_applied.connect`/`.emit` assumptions anywhere else that imports `slaktbusken.ui.dialogs.filter_dialog.FilterDialog` or `slaktbusken.ui.person_list_panel.FilterCriteria` | any remaining call sites found by a repository-wide search before implementation | `filter_dialog.py` becomes a package and `filter_applied`'s payload type changes from `FilterCriteria` to `FilterModel`; `__init__.py` re-exports `FilterDialog` so the import path `slaktbusken.ui.dialogs.filter_dialog.FilterDialog` keeps working, but any test asserting on `FilterCriteria` fields must move to `FilterModel` fields. | OQ-3, Req 21.7 |

No test outside this table is expected to need a behavior change; tests that exercise `build_person_display_list`, `PersonDisplayInfo`, column rendering, candidate indicators, research indicators, DNA company icons, or any other part of `PersonListPanel` untouched by this feature continue to pass unmodified, since `PersonDisplayInfo` and its construction are not changed by this design.

## Table of final Swedish labels

| Element | Swedish label | Notes |
|---|---|---|
| Dialog title | Filtrera personlistan | unchanged from current `FilterDialog` |
| Tab 1 | Allmänt | General |
| Tab 2 | Händelser och platser | Events and Places |
| Tab 3 | Släktskap | Relationships |
| Tab 4 | DNA och Kluster | DNA and Clusters (OQ-3) |
| Tab 5 | Forskningsärenden | Research Cases, unchanged group box title from today |
| Tab label with count | "{label} ({N})" | e.g. "Händelser och platser (3)" |
| OK button | OK | matches Qt platform convention used elsewhere in the app |
| Apply button | Verkställ | distinct from the old single "Filtrera" button, which is removed. Decided (confirmed by the user). |
| Cancel button | Avbryt | matches `delete_person_dialog.py`/`relationship_dialog.py` convention |
| Sidebar heading | Aktiva filter ({N}) | OQ-19 |
| Sidebar AND note | Alla villkor kombineras med OCH | shown whenever ≥1 entry is listed |
| Clear-all link | Rensa alla filter | OQ-19 |
| Sidebar remove button tooltip | Ta bort detta villkor | per entry |
| Dialog title (`FILTER_DIALOG_TITLE`) | Filter | defined in `ui/swedish_locale.py` together with the other filter labels (Decision 3) |
| Given names field | Förnamn | existing label, moved |
| Surname field | Efternamn | existing label, moved |
| Birth surname field | Födelseefternamn | new (OQ-7) |
| Title field | Titel | existing, moved |
| Occupation field | Yrke | existing, moved |
| Notes field | Anteckningar | new |
| Gender field | Kön | new |
| Gender: All | Alla | Neutral_State |
| Gender: Male | Man | `SEX_LABELS["M"]` |
| Gender: Female | Kvinna | `SEX_LABELS["F"]` |
| Gender: Other | Annat | `SEX_LABELS["X"]` |
| Gender: Unknown | Okänt | `SEX_LABELS["U"]`, also the OQ-21 fallback |
| Place_Filter field | Plats | new; replaces "Församling" |
| Place_Filter placeholder | — Välj plats — | `FilterPlaceSelector`'s empty state, distinct from the event editor's "(ingen plats)" since no-restriction here is not "no place" |
| Event_Condition section heading | Händelsevillkor | |
| Add Event_Condition button | Lägg till villkor | matches `edit_photo_dialog.py`'s "Lägg till" convention with a qualifying noun |
| Remove Event_Condition button | Ta bort | matches existing convention |
| Add disabled tooltip (at 20) | Högst 20 händelsevillkor kan läggas till. | Req 10.2 |
| Condition_Type: Has | Har | |
| Condition_Type: Missing | Saknar | |
| Condition_Type: Multiple | Flera | |
| Event type: All_Event_Types | Alla händelsetyper | |
| Event type labels | *(from `EVENT_TYPE_LABELS`)* | e.g. "Födelse", "Död", "Vigsel", "Flytt"; a type with no label shows its key verbatim (Req 24.3) |
| Date from field | Från | |
| Date to field | Till | |
| Date range error (12.11) | "{villkor}: Från-datumet ligger efter till-datumet." | names the condition by its event type / position. Decided (text approved by the user). |
| Date unreadable error (12.12) | "{fält}: Datumet kunde inte läsas." | Decided (text approved by the user). |
| Place option: Empty | — | no restriction, Req 13.2 default |
| Place option: Has place | Har plats | |
| Place option: Missing place | Saknar plats | |
| Place option: Specific place | Viss plats | reveals `FilterPlaceSelector` |
| Source option: All | Alla | |
| Source option: Has source | Har källa | |
| Source option: Missing source | Saknar källa | |
| Cause of death option: All | Alla | |
| Cause of death option: Has | Har dödsorsak | |
| Cause of death option: Missing | Saknar dödsorsak | |
| Cause of death option: Specific | Viss dödsorsak | reveals text field |
| Cause of death text placeholder | Dödsorsak innehåller... | |
| Biological Parents field | Biologiska föräldrar | OQ-19 |
| Biological Parents: All | Alla | |
| Biological Parents: Has both | Har båda | |
| Biological Parents: Missing exactly one | Saknar exakt en | |
| Biological Parents: Missing at least one | Saknar minst en | |
| Biological Parents: Missing both | Saknar båda | |
| Children field | Barn | |
| Partners field | Partner | |
| Siblings field | Syskon | |
| Has / Missing (Children/Partners/Siblings) | Har / Saknar | |
| Siblings: Has biological | Har biologiska | New option, key `has_biological` (Requirement 16.13). |
| Siblings: Has biological, adoptive and/or foster | Har biologiska, adoptiv och/eller foster | Replaces the label "Har" for the Siblings key `has` only; the meaning is unchanged. The Sidebar entry for Siblings uses the same labels. |
| Ancestor_Filter section | Förfäder till | |
| Descendant_Filter section | Efterkommande till | |
| Include adoptive checkbox | Inkludera adoptivrelationer | |
| Include foster checkbox | Inkludera fosterrelationer | |
| Missing person indication | (saknad person) | OQ-17, matches event editor's dangling-place convention in spirit. Decided (text approved by the user). |
| Missing place indication | (okänd plats) | matches `EventEditor._select_place`'s `"(okänd plats: {id})"` pattern, shortened for the filter label. Decided (text approved by the user). |
| DNA profile field | DNA-profil | |
| Profile: All | Alla | |
| Profile: Has DNA profile | Har DNA-profil | |
| Profile: Missing DNA profile | Saknar DNA-profil | |
| DNA_Match_Filter field | DNA-träff med | |
| DNA_Match_Filter placeholder | — Välj person — | |
| Cluster field | Kluster | unchanged from current `FilterDialog` |
| Cluster placeholder | Klusternamn... | unchanged |
| Research Cases: Cases field | Ärenden | unchanged |
| Research Cases: Status field | Status | unchanged |
| Research Cases: Actions field | Åtgärder | unchanged |
| Research "not applicable" tooltip | Gäller inte personer som saknar forskningsärenden. | unchanged, `_RESEARCH_NOT_APPLICABLE_TIP` |
| Generic apply failure | Filtret kunde inte tillämpas. | Req 6.15 |
| Source_Filter field | Källa | Req 26.1; sidebar name "Källfilter" in the description "Källa: <title>" |
| Source_Filter placeholder | — Välj källa — | Req 26.1 |
| Missing source indication | (okänd källa) | Req 26.4 |
| Sidebar entry, Source_Filter | Källa: <title> | title shortened to about 60 characters with "…", full title as tooltip, Req 26.7 |
| Sidebar entry, DNA_Match_Filter from context menu | DNA-träff med: <name (years)> | Req 18.19 |
| No DNA profile message | Personen har inga DNA-profiler registrerade. | existing text, Req 18.18 |

Every entry above is either copied verbatim from an existing Swedish label already shown elsewhere in the application (`swedish_locale.py`, the current `filter_dialog.py`, or a sibling dialog's button/tooltip convention) or is a newly coined but plain, descriptive Swedish phrase following the same house style (short noun phrases for fields, imperative verbs for buttons), satisfying Requirement 24's "no raw English or internal identifier visible" rule with the single documented fallback (an unmapped event type key, Req 24.3).

## ASCII sketches

### Tab 1 — Allmänt (General)

```
+--------------------------------------------------------------+------------------+
| Allmänt | Händelser och platser | Släktskap | DNA och Kluster| Aktiva filter (2)|
| Forskningsärenden                                            |------------------|
+---------------------------------------------------------------+ [x] Förnamn:     |
|                                                                 |     "Anna"      |
|  Förnamn:         [______________________]                     | [x] Kön: Kvinna |
|  Efternamn:        [______________________]                    |                 |
|  Födelseefternamn: [______________________]                    | Alla villkor    |
|                                                                  | kombineras med  |
|  Kön:  ( ) Alla  ( ) Man  (o) Kvinna  ( ) Annat  ( ) Okänt       | OCH             |
|                                                                  |                 |
|  Titel:            [______________________]                    | Rensa alla      |
|  Yrke:              [______________________]                   | filter          |
|  Anteckningar:      [______________________]                    |                 |
|                                                                  |                 |
+------------------------------------------------------------------+------------------+
|                                            [ Avbryt ]  [ Verkställ ]  [ OK ]        |
+--------------------------------------------------------------------------------------+
```

### Tab 2 — Händelser och platser (Events and Places)

```
+--------------------------------------------------------------+------------------+
| Allmänt | [Händelser och platser (4)] | Släktskap | ...      | Aktiva filter (4)|
+----------------------------------------------------------------+------------------+
|  Plats:  [ — Välj plats —                           v]          | [x] Plats:      |
|                                                                   |    Uppsala      |
|  Händelsevillkor                                     [+ Lägg till villkor]        |
|  +------------------------------------------------------------+  | [x] Vigsel: Har,|
|  | Har v | Vigsel         v | Från [1830____] Till [1840____] |  |    1830-1840,   |
|  |       | Plats: Viss plats [Uppsala        v]               |  |    plats        |
|  |       | Källa: Alla v    Dödsorsak: (hidden, not Death)    |  |    Uppsala      |
|  |                                                   [Ta bort] |  |                 |
|  +------------------------------------------------------------+  | [x] Född: Har,  |
|  | Saknar v | Död        v | (date/place/source hidden)       |  |    saknar       |
|  |                                                   [Ta bort] |  |    dödsorsak    |
|  +------------------------------------------------------------+  |                 |
|  | Har v | Död            v | Dödsorsak: Har dödsorsak         |  | [x] Född: 2+    |
|  |                                                   [Ta bort] |  |                 |
|  +------------------------------------------------------------+  | Rensa alla      |
|  | Flera v | Födelse      v | (date/place/source hidden)       |  | filter          |
|  |                                                   [Ta bort] |  |                 |
|  +------------------------------------------------------------+  |                 |
+----------------------------------------------------------------+------------------+
|                                            [ Avbryt ]  [ Verkställ ]  [ OK ]        |
+--------------------------------------------------------------------------------------+
```

### Tab 3 — Släktskap (Relationships)

```
+--------------------------------------------------------------+------------------+
| Allmänt | Händelser och platser | [Släktskap (2)] | DNA...   | Aktiva filter (2)|
+----------------------------------------------------------------+------------------+
|  Biologiska föräldrar: ( ) Alla (o) Har båda ( ) Saknar exakt en | [x] Biologiska  |
|                         ( ) Saknar minst en ( ) Saknar båda       |    föräldrar:   |
|                                                                    |    Har båda     |
|  Barn:     ( ) Alla ( ) Har ( ) Saknar                             |                 |
|  Partner:  ( ) Alla ( ) Har ( ) Saknar                             | [x] Förfäder    |
|  Syskon:   ( ) Alla ( ) Har biologiska ( ) Har biologiska, adoptiv och/eller foster ( ) Saknar |
|                                                                     |    Andersson    |
|  Förfäder till:      [ — Välj person —                v]          |                 |
|     [ ] Inkludera adoptivrelationer                                | Rensa alla      |
|     [ ] Inkludera fosterrelationer                                 | filter          |
|                                                                     |                 |
|  Efterkommande till: [ — Välj person —                v]          |                 |
|     [ ] Inkludera adoptivrelationer                                |                 |
|     [ ] Inkludera fosterrelationer                                 |                 |
+----------------------------------------------------------------+------------------+
|                                            [ Avbryt ]  [ Verkställ ]  [ OK ]        |
+--------------------------------------------------------------------------------------+
```

### Tab 4 — DNA och Kluster (DNA and Clusters)

```
+--------------------------------------------------------------+------------------+
| Allmänt | Händelser och platser | Släktskap | [DNA och Kluster (2)] | Aktiva (2) |
+----------------------------------------------------------------+------------------+
|  DNA-profil: ( ) Alla ( ) Har DNA-profil ( ) Saknar DNA-profil    | [x] DNA-träff   |
|                                                                     |    med: Maria   |
|  DNA-träff med: [ — Välj person —                    v]           |    Svensson     |
|                                                                     |                 |
|  Kluster:       [ Klusternamn...                      ]           | [x] Kluster:    |
|                                                                     |    "Svensson-   |
|                                                                     |    grenen"      |
|                                                                     |                 |
|                                                                     | Rensa alla      |
|                                                                     | filter          |
+----------------------------------------------------------------+------------------+
|                                            [ Avbryt ]  [ Verkställ ]  [ OK ]        |
+--------------------------------------------------------------------------------------+
```

### Tab 5 — Forskningsärenden (Research Cases)

```
+--------------------------------------------------------------+------------------+
| Allmänt | Händelser och platser | Släktskap | DNA och Kluster | [Forskningsärenden (1)] | Aktiva (1) |
+----------------------------------------------------------------+------------------+
|  Ärenden:   [ Alla personer                           v]          | [x] Status:     |
|  Status:    [ Minst ett ej avslutat ärende            v]          |    Minst ett ej |
|  Åtgärder:  [ Alla åtgärder                           v]          |    avslutat     |
|                                                                     |    ärende       |
|  (When Ärenden = "Saknar forskningsärenden": Status and Åtgärder  |                 |
|   are disabled and show the tooltip "Gäller inte personer som     | Rensa alla      |
|   saknar forskningsärenden.")                                     | filter          |
+----------------------------------------------------------------+------------------+
|                                            [ Avbryt ]  [ Verkställ ]  [ OK ]        |
+--------------------------------------------------------------------------------------+
```
