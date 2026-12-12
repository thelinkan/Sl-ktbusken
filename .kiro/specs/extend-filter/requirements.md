# Requirements Document

## Introduction

The person list filter of Släktbusken is redesigned into a tabbed filter dialog with an always visible sidebar of active filter conditions. The dialog gets five tabs: General, Events and Places, Relationships, DNA and Clusters ("DNA och Kluster") and Research Cases. All active conditions are combined with logical AND. The filter adds gender, a note filter, a place filter based on the place hierarchy, dynamic event conditions (has, missing, multiple), relationship filters, ancestor and descendant filters, and DNA profile and DNA match filters. The old event type checkboxes and the birth, death and marriage year ranges are replaced by Event_Conditions, which support a date range for every event type. The existing cluster name filter moves into the DNA and Clusters tab with unchanged behavior. The existing research case filters move to their own tab with unchanged behavior. The dialog keeps its edited settings separate from the applied settings, with OK, Apply and Cancel buttons.

Target version: 0.4.0, the application (program) version. The project file format is unchanged. See OQ-1 (Resolved).

This document was written after analysing the current code: `ui/dialogs/filter_dialog.py` (FilterDialog), `ui/person_list_panel.py` (FilterCriteria, `filter_persons`, `build_person_display_list`, `PersonListPanel`), `ui/window_geometry.py`, `persistence/app_settings_io.py`, `model/` (Person, Event, DateValue, Place, Family, Dna), `model/date_semantics.py`, `model/event_citations.py`, `services/lineage_computer.py`, `services/cluster_filter.py`, `ui/swedish_locale.py` and `tests/test_ui/test_person_list_filter.py`. Findings that conflict with the starter or leave a decision open are listed in the section "Open Questions". Answered questions are marked "Resolved" with the decision. Questions without an answer keep their recommended default, are marked "Accepted default, may be revisited", and let the design proceed.

### Findings from the current code that shape the requirements

- The existing filter has these fields: title, given name, surname, occupation, event type checkboxes, birth, death and marriage year ranges, parish name, DNA cluster name, and three research case selectors. The starter specification does not mention the event type checkboxes, the three year ranges or the DNA cluster field. The checkboxes and year ranges are replaced by Event_Conditions, and the cluster field moves to the DNA and Clusters tab (OQ-3, Resolved).
- Title and occupation filters already exist. Only the note filter, the birth surname field and gender are new.
- The parish filter compares the typed text with the lowercase name of places of type `parish`, plus places of type `church` or `cemetery` directly under such a parish. It looks only at the events where the person is a participant. The place editor migrates Swedish `parish` places to the region level key `socken`, which the parish filter no longer recognises. The new Place_Filter does not preserve this behavior (OQ-4, Resolved).
- The filter runs on `PersonDisplayInfo` rows precomputed on each refresh, so the filter has no access to events, families or DNA data. The person list re-evaluates the stored criteria whenever the filtered view is rebuilt, so data changes are reflected without reapplying.
- Dates are `DateValue` objects with qualifier, precision, an ISO value, an optional range end, a calendar and an unparsed form. `date_semantics.date_bounds()` yields earliest and latest day, with open bounds, and reports unknown bounds for unparsed dates and for Julian dates in the Swedish calendar window (OQ-2).
- A citation can sit in four places on an event: the event, its date, its place and its from-place (`event_citations.py`). All four count as an associated source (OQ-9, Resolved).
- Parentage types in the data are `biological`, `adoptive`, `foster`, `step`, `legal` and `unknown_donor`. A child without an explicit link counts as biological in the person detail panel but gets no edge in the relationship graph builder. The filter follows the graph builder rule and uses explicit links only (OQ-12, Resolved). `LineageComputer` ignores the parentage type and excludes the starting person.
- No shared place selector widget exists. `event_editor.py`, `residence_editor.py` and `residents_dialog.py` each fill their own `QComboBox` with a `QCompleter`. Date entry is built inline in the event editor (`DateFormState`, qualifier combo). Person selectors exist as `PersonSearchWidget` and `SearchComboBox` (OQ-20).
- Window geometry is restored and recorded for every `QDialog` by `WindowGeometryKeeper`, keyed by class name, and recorded on every hide. Splitter state has a precedent in `AppSettings.comparison_window_state`.
- Labels are Swedish literals in the code, with enumeration labels in `swedish_locale.py`. No Qt translation catalogue exists. The filter labels, including the dialog title constant `FILTER_DIALOG_TITLE` ("Filter"), live in `ui/swedish_locale.py` (see the design label table).
- In stored given names the asterisk `*` marks the call name (tilltalsnamn). The old filter compared the search text literally, so a search text containing `*` matched nothing. The new filter ignores the asterisk on both sides (OQ-27, Resolved).

## Glossary

- **Filter_Dialog**: The redesigned person list filter dialog, replacing `FilterDialog` in `ui/dialogs/filter_dialog.py`.
- **Filter_Model**: The single shared data model holding every filter setting of all five tabs. It exists as an Edited_State and as an Applied_State.
- **Edited_State**: The copy of the Filter_Model that the tabs and the Sidebar show and change.
- **Applied_State**: The copy of the Filter_Model that the Person_List_Panel uses to filter the list.
- **Neutral_State**: The value of a filter setting that places no restriction on the result.
- **Active_Condition**: A filter setting that differs from the Neutral_State. An Event_Condition with several parts counts as one Active_Condition.
- **Sidebar**: The panel to the right of the tab content that lists all Active_Conditions of the Edited_State.
- **Tab_Count**: The number of Active_Conditions belonging to one tab, shown in the tab label.
- **Total_Count**: The number of Active_Conditions in all tabs, shown in the Sidebar heading.
- **Event_Condition**: One dynamic condition in the Events and Places tab, with a Condition_Type, an event type and optional date range, place, source and cause of death settings.
- **Condition_Type**: One of Has, Missing or Multiple.
- **All_Event_Types**: The extra event type option that stands for any event type.
- **Person_Events**: The events of one person (OQ-8, accepted default): the events that list the person as participant plus the events in `event_ids` of families where the person is a partner, counted once per event id.
- **Place_Filter**: The general place filter of the Events and Places tab. It accepts any existing place of any type and level, chosen with the Place_Selector.
- **Place_Selector**: The existing place combo selection widget used when adding or editing the place of an event. The user picks an existing place from it. The Event_Condition place setting uses the same selector, extended with the filter-specific options Has place and Missing place.
- **DNA_Clusters_Tab**: The fourth tab, labelled "DNA och Kluster" (English descriptive name "DNA and Clusters"). It holds the DNA profile setting, the DNA_Match_Filter and the Cluster_Filter.
- **Cluster_Filter**: The existing cluster name filter with its autocomplete, moved into the DNA_Clusters_Tab with unchanged behavior.
- **Descendant_Place**: A place that has the selected place as direct or indirect parent through `parent_place_id`.
- **Place_Option**: The filter-specific state of the event place setting: Empty, Has place, Missing place or Specific place.
- **Biological_Parent**: A parent of a person through a `ParentChildLink` with `parentage_type` equal to `biological`. Only explicit `ParentChildLink` records count. A child in a `Family` without an explicit link is not biologically linked (OQ-12, Resolved).
- **Ancestor_Filter**: The filter on the Relationships tab that includes the ancestors of a selected person.
- **Descendant_Filter**: The filter on the Relationships tab that includes the descendants of a selected person.
- **DNA_Match_Filter**: The filter on the DNA_Clusters_Tab that includes persons with a registered `DnaMatch` against a selected person.
- **Source_Filter**: The setting "Källfilter" ("Källa") on the Events and Places tab. It holds an optional source id and includes exactly the persons that `services/source_stats.compute_usage_stats(source_id, events, residences).person_ids` reports for that source.
- **Context_Filter_Action**: One of the two actions "Filtrera på DNA-träffar" (person context menu) and "Filtrera källans personer" (Källredigerare), which set the Applied_State from a single choice.
- **Person_List_Panel**: `PersonListPanel` in `ui/person_list_panel.py`, including the toggle button, the filter button and the person counter.
- **Geometry_Keeper**: `WindowGeometryKeeper` in `ui/window_geometry.py`.
- **App_Settings**: `AppSettings` in `persistence/app_settings_io.py`, stored per computer.
- **Project_Data**: The current `ProjectData` of the open project, including unsaved changes.
- **Date_Bounds**: The result of `date_semantics.date_bounds()` for a `DateValue`: earliest day, latest day, and whether the bounds are known.
- **Maximum_Event_Conditions**: The maximum number of Event_Conditions in one filter, equal to 20.

## Requirements

### Requirement 1: Shared filter model

**User Story:** As a maintainer, I want one filter model for all tabs, so that filtering, the sidebar and the counts never disagree.

#### Acceptance Criteria

1. THE Filter_Model SHALL hold the settings of the General, Events and Places, Relationships, DNA and Clusters and Research Cases tabs, with each setting belonging to exactly one of these five tabs.
2. THE Filter_Model SHALL represent the Neutral_State of every setting as a value that is not equal to any value representing an Active_Condition of that setting, so that a test can classify each setting as neutral or active without ambiguity.
3. THE Filter_Model SHALL provide, for every Active_Condition, a non-empty description, the single tab it belongs to, and a reset operation that returns the setting to its Neutral_State without changing any other setting.
4. WHEN a Tab_Count is requested for a tab, THE Filter_Model SHALL return the number of Active_Conditions belonging to that tab as an integer from 0 to the number of settings on that tab.
5. WHEN the Total_Count is requested, THE Filter_Model SHALL return the sum of the five Tab_Counts.
6. THE Filter_Model SHALL hold a collection of Event_Conditions containing 0 to Maximum_Event_Conditions entries, and SHALL count each entry as one Active_Condition in the Events and Places Tab_Count.
7. IF an Event_Condition is added when the collection already holds Maximum_Event_Conditions entries, THEN THE Filter_Model SHALL reject the addition, leave the collection unchanged, and indicate the rejection to the caller.
8. THE Filter_Model SHALL be usable for filtering, for reading counts, and for resetting conditions without a Filter_Dialog instance existing.
9. WHEN the Filter_Dialog displays the Sidebar content, the Tab_Counts or the Total_Count, THE Filter_Dialog SHALL obtain each value from the Filter_Model at display time and SHALL store no separate copy of any of them.
10. WHEN a new filter setting is added to the Filter_Model, THE Filter_Model SHALL keep the values, Neutral_State, descriptions and reset behavior of all existing settings unchanged, and SHALL include the new setting in its tab's Tab_Count and in the Total_Count.

### Requirement 2: Tabbed dialog layout

**User Story:** As a researcher, I want the filter grouped in tabs, so that I find the right setting without a crowded dialog.

#### Acceptance Criteria

1. THE Filter_Dialog SHALL present exactly five tabs, labelled General, Events and Places, Relationships, DNA and Clusters ("DNA och Kluster"), and Research Cases, in that order from left to right.
2. THE Filter_Dialog SHALL present the Sidebar to the right of the tab content, outside the tab content area.
3. THE Filter_Dialog SHALL present the buttons Cancel, Apply and OK.
4. WHEN the user switches tab, THE Filter_Dialog SHALL keep the settings of all tabs unchanged, including settings on tabs that are not shown.
5. WHEN the user switches tab, THE Filter_Dialog SHALL keep its width and height unchanged.
6. WHILE the tab content is larger than the available area, THE Filter_Dialog SHALL make the tab content scrollable.
7. WHILE the tab content scrolls, THE Filter_Dialog SHALL keep the Sidebar visible and unchanged in position.
8. WHILE the Sidebar content is larger than the available area, THE Filter_Dialog SHALL make the Sidebar content scrollable independently of the tab content.
9. WHEN a tab has one or more Active_Conditions, THE Filter_Dialog SHALL append its Tab_Count in parentheses to that tab's label, for example "Events and Places (3)".
10. WHEN a tab has no Active_Conditions, THE Filter_Dialog SHALL show that tab's label without a count.
11. WHEN the number of Active_Conditions on any tab changes, THE Filter_Dialog SHALL update that tab's label to match the new Tab_Count before the next user input is processed.

### Requirement 3: Window behavior and geometry persistence

**User Story:** As a researcher, I want the filter dialog to open where and how large I left it, so that I do not rearrange it every time.

#### Acceptance Criteria

1. THE Filter_Dialog SHALL allow the user to move it by dragging the title bar and to resize it by dragging its edges.
2. THE Filter_Dialog SHALL enforce a minimum size of 640 by 480 pixels and SHALL keep all controls reachable, by scrolling where needed, at every screen resolution supported by the rest of the application (OQ-25, Resolved).
3. THE Filter_Dialog SHALL provide a splitter between the tab content and the Sidebar, which the user can drag to change the width split.
4. WHEN the Filter_Dialog is first shown, THE Geometry_Keeper SHALL restore the recorded position and size of the Filter_Dialog.
5. WHEN the Filter_Dialog is hidden, THE Geometry_Keeper SHALL record the position and size of the Filter_Dialog.
6. WHEN the Filter_Dialog is hidden, THE Filter_Dialog SHALL record the width split of the splitter together with the window geometry.
7. WHEN the Filter_Dialog is first shown, THE Filter_Dialog SHALL restore the recorded width split.
8. IF the recorded width split is missing, not numeric, or leaves either splitter pane narrower than its minimum width, THEN THE Filter_Dialog SHALL use the default width split and SHALL show no error to the user.
9. WHEN the user cancels the Filter_Dialog, THE Filter_Dialog SHALL record the window geometry and the width split as it does when hidden, and SHALL discard no geometry changes.
10. THE Filter_Dialog SHALL store the geometry and the width split in the App_Settings through the existing persistence of window geometry and window state, and SHALL NOT introduce a new general-purpose persistence mechanism.
11. THE Filter_Dialog SHALL NOT store the last active tab.
12. WHEN the Filter_Dialog is first shown, THE Filter_Dialog SHALL open on the General tab.

### Requirement 4: Active filters sidebar presentation

**User Story:** As a researcher, I want to see every active condition in one place, so that I know what restricts the list.

#### Acceptance Criteria

1. THE Sidebar SHALL show the heading "Active filters (N)", where N is the Total_Count.
2. THE Sidebar SHALL list every Active_Condition of the Edited_State, including those in tabs that are not visible.
3. THE Sidebar SHALL list no setting that is in the Neutral_State.
4. THE Sidebar SHALL describe each Active_Condition in one entry of at most 100 characters that contains the setting name and its value, and SHALL truncate longer values with an ellipsis so that the entry stays within 100 characters.
5. THE Sidebar SHALL present all parts of one Event_Condition (event type, date range, place, source requirement and cause of death) together in exactly one entry.
6. THE Sidebar SHALL display the text "AND" or an equivalent statement that all listed conditions are combined with AND, whenever the Sidebar lists one or more entries.
7. THE Sidebar SHALL count an Event_Condition with event type, date range, place, source requirement and cause of death as one Active_Condition, so that it adds exactly 1 to the Total_Count.
8. THE Sidebar SHALL count each of the following as one Active_Condition when it is not in the Neutral_State: each name field, gender, each of Title, Occupation and Notes, the Place_Filter, each Event_Condition, each of biological parents, children, partners, siblings, Ancestor_Filter and Descendant_Filter, each of profile existence, the DNA_Match_Filter and the Cluster_Filter (the Cluster_Filter counts as one Active_Condition on the DNA_Clusters_Tab), the Source_Filter (one Active_Condition on the Events and Places tab), and each of the three research case selectors.
9. WHEN the Edited_State changes, THE Sidebar SHALL update the heading count and the entry list to match the new Edited_State within 500 milliseconds, without a user action.
10. WHEN the Edited_State has no Active_Conditions, THE Sidebar SHALL show the heading "Active filters (0)" and no condition entries.
11. THE Sidebar SHALL show a "Clear all filters" link.
12. WHEN the user activates the "Clear all filters" link, THE Sidebar SHALL set every setting of the Edited_State to the Neutral_State and show the heading "Active filters (0)" with no condition entries.
13. THE Sidebar SHALL wrap the text of each entry over several lines when it is wider than the Sidebar, so that the whole entry text and its remove button stay visible without horizontal scrolling at any Sidebar width the splitter allows; the remove button SHALL stay at the right edge, top-aligned with the entry, and the entry's tooltip SHALL keep the full text.

### Requirement 5: Active filters sidebar interaction

**User Story:** As a researcher, I want to jump to or remove a condition from the sidebar, so that I adjust the filter quickly.

#### Acceptance Criteria

1. WHEN the user clicks an Active_Condition in the Sidebar, THE Filter_Dialog SHALL show the tab that holds the Active_Condition within 200 ms and move the keyboard focus to the field of that Active_Condition.
2. WHEN the user clicks an Event_Condition in the Sidebar, THE Filter_Dialog SHALL show the Events and Places tab within 200 ms and move the keyboard focus to that Event_Condition.
3. WHEN the user clicks an Active_Condition in the Sidebar while the tab holding that Active_Condition is already shown, THE Filter_Dialog SHALL keep that tab shown and move the keyboard focus to the field of that Active_Condition.
4. THE Sidebar SHALL provide one remove button on each Active_Condition entry and on each Event_Condition entry.
5. WHEN the user presses the remove button of an Active_Condition that is not an Event_Condition, THE Filter_Dialog SHALL reset the settings of that Active_Condition in the Edited_State to the Neutral_State and leave all other settings of the Edited_State unchanged.
6. WHEN the user presses the remove button of an Event_Condition, THE Filter_Dialog SHALL remove that Event_Condition from the Edited_State and leave all other settings of the Edited_State unchanged.
7. WHEN the user presses the remove button of an Active_Condition, THE Filter_Dialog SHALL update the controls of the owning tab to show the Neutral_State and remove the entry from the Sidebar within 200 ms.
8. WHEN the user presses "Clear all filters", THE Filter_Dialog SHALL reset every setting of the Edited_State to the Neutral_State, remove every Event_Condition from the Edited_State, and update the controls of all tabs and the Sidebar to show the Neutral_State within 200 ms.
9. THE Filter_Dialog SHALL provide no control that clears only the settings of the current tab.
10. IF the Active_Condition or Event_Condition that the user clicked in the Sidebar no longer exists in the Edited_State, THEN THE Filter_Dialog SHALL remove its entry from the Sidebar and leave the shown tab and the Edited_State unchanged.

### Requirement 6: Applying and cancelling

**User Story:** As a researcher, I want to try settings and cancel them, so that the list changes only when I decide.

#### Acceptance Criteria

1. THE Filter_Dialog SHALL keep the Applied_State separate from the Edited_State, so that a change to the Edited_State leaves the Applied_State unchanged until the user presses OK or Apply.
2. WHILE the user edits settings in the Filter_Dialog, THE Person_List_Panel SHALL keep filtering with the Applied_State.
3. WHEN the user presses OK, THE Filter_Dialog SHALL copy the Edited_State into the Applied_State, update the Person_List_Panel, and close.
4. WHEN the user presses Apply, THE Filter_Dialog SHALL copy the Edited_State into the Applied_State, update the Person_List_Panel, and stay open with the Edited_State equal to the Applied_State.
5. WHEN the user presses Cancel, THE Filter_Dialog SHALL close and discard every change made to the Edited_State since the most recent application or since the dialog was opened, whichever is later, and SHALL leave the Applied_State unchanged.
6. WHEN the user closes the Filter_Dialog with the window close button, THE Filter_Dialog SHALL behave as if the user pressed Cancel.
7. WHEN the Filter_Dialog is closed without applying, THE Filter_Dialog SHALL reset the Edited_State to equal the Applied_State.
8. WHEN the user opens the Filter_Dialog, THE Filter_Dialog SHALL show the values of the Applied_State in every tab and in the Sidebar.
9. WHEN the user has applied state A, opens the Filter_Dialog, changes to B, presses Apply, changes to C and presses Cancel, THE Person_List_Panel SHALL keep filtering with B.
10. WHEN the user presses "Clear all filters", THE Filter_Dialog SHALL reset the Edited_State to the cleared values, and THE Person_List_Panel SHALL keep filtering with the Applied_State until the user presses OK or Apply.
11. WHILE the user edits settings, THE Filter_Dialog SHALL NOT display a result count or a result preview, and SHALL NOT run a filter computation against the person data.
12. WHILE the user edits settings, THE Person_List_Panel SHALL NOT change the displayed list or the person counter.
13. WHEN the Edited_State is applied, THE Person_List_Panel SHALL update the displayed list and the person counter to match the persons that pass the Applied_State, before the next user input is processed.
14. WHEN the Edited_State is applied and the Person_List_Panel is showing the all-persons view, THE Person_List_Panel SHALL switch to the filtered view, as `apply_filter` does today.
15. IF applying the Edited_State fails, THEN THE Filter_Dialog SHALL stay open, SHALL show an error message indicating that the filter could not be applied, and SHALL leave the Applied_State, the Edited_State and the displayed list unchanged.

### Requirement 7: General tab, names and gender

**User Story:** As a researcher, I want to filter on names and gender, so that I narrow the list to the persons I search.

#### Acceptance Criteria

1. THE General tab SHALL provide the text fields Given names and Surname, each accepting 1 to 100 characters.
2. WHEN the Given names field has text, THE Filter_Model SHALL remove every asterisk `*` and the leading and trailing whitespace from the search text, remove every asterisk `*` from the stored given names of each Name record, and include a person if at least one Name record contains the resulting search text as a case-insensitive substring of the resulting given names (OQ-27, Resolved).
3. WHEN the Surname field has text, THE Filter_Model SHALL include a person if at least one Name record of the person contains the text, after removal of leading and trailing whitespace, as a case-insensitive substring of the surname.
4. WHEN both Given names and Surname have text, THE Filter_Model SHALL include a person only if the Given names condition and the Surname condition are each satisfied, and SHALL allow different Name records of the person to satisfy each condition, as the existing filter does.
5. THE General tab SHALL provide the text field Birth surname, accepting 1 to 100 characters, with semantics defined in OQ-7 (accepted default).
6. WHEN the Birth surname field has text, THE Filter_Model SHALL include a person if at least one Name record of type `birth` contains the text, after removal of leading and trailing whitespace, as a case-insensitive substring of the surname (OQ-7, accepted default).
7. THE General tab SHALL provide a gender setting with the options All, Male, Female, Other and Unknown, with All as default and as Neutral_State.
8. WHEN the gender setting is Male, Female, Other or Unknown, THE Filter_Model SHALL include a person whose `sex` value is `M`, `F`, `X` or `U` respectively, and SHALL exclude every other person.
9. WHEN the gender setting is All, THE Filter_Model SHALL apply no gender restriction.
10. IF a person has a `sex` value that is empty or outside `M`, `F`, `X` and `U`, THEN THE Filter_Model SHALL treat the value as Unknown (OQ-21, accepted default).
11. WHEN a text field of the General tab is empty, has only whitespace, or, for the Given names field, consists only of whitespace and asterisks `*`, THE Filter_Model SHALL apply no restriction for that field and SHALL count the field as not an Active_Condition.
12. IF a person has no Name record that satisfies a text field of Given names, Surname or Birth surname that has text, THEN THE Filter_Model SHALL exclude that person, including a person with no Name records.
13. WHEN the Given names field has the text "Torbjörn*", THE Filter_Model SHALL return the same persons as for the text "Torbjörn", and SHALL include a person whose stored given names are "Lars *Torbjörn" as well as a person whose stored given names are "Torbjörn".
14. THE Filter_Model SHALL match the Given names, Surname, Birth surname, Title, Occupation and Notes fields partially, as a case-insensitive substring of the stored value, and SHALL NOT require equality or a match at the start of the value.

### Requirement 8: General tab, title, occupation and notes

**User Story:** As a researcher, I want to filter on title, occupation and notes, so that I find persons by registered facts.

#### Acceptance Criteria

1. THE General tab SHALL provide the plain text fields Title, Occupation and Notes, each accepting 0 to 500 characters.
2. WHEN a field among Title, Occupation and Notes has text, THE Filter_Model SHALL include a person whose corresponding value contains the text as a case-insensitive substring.
3. WHEN the Occupation field has the text "smith", THE Filter_Model SHALL include persons with the occupation "blacksmith", "goldsmith" and "silversmith".
4. WHEN the Notes field has text, THE Filter_Model SHALL match the text against the `notes` value of the person only.
5. WHEN the Notes field has text, THE Filter_Model SHALL leave the notes of events, sources, research cases and other entities out of the match, so that a person whose only match is in such a note is excluded.
6. IF a person has no value or an empty value for a field and that field has text, THEN THE Filter_Model SHALL exclude that person.
7. IF a field among Title, Occupation and Notes is empty or contains only whitespace, THEN THE Filter_Model SHALL apply no restriction for that field.
8. THE General tab SHALL provide no Has or Missing option for Title, Occupation or Notes.
9. THE Filter_Dialog SHALL provide no life status filter.

### Requirement 9: General place filter

**User Story:** As a researcher, I want to restrict the list to persons connected to a place and everything under it, so that I research one area.

#### Acceptance Criteria

1. THE Events and Places tab SHALL provide the Place_Filter, which replaces the existing parish field, and SHALL NOT provide the parish text field.
2. THE Place_Filter SHALL accept exactly one existing place of any place type from any level of the existing place hierarchy, including places of type `parish` and `socken` (OQ-4, Resolved).
3. THE Place_Filter SHALL use the Place_Selector for choosing the place, so that the user picks an existing place from the same selection widget that is used when adding or editing the place of an event, and THE Place_Filter SHALL provide no free-text input and no partial-name matching.
4. WHEN the user chooses a place in the Place_Selector, THE Place_Filter SHALL identify the selected place by its place id and SHALL show the place name in the field.
5. WHEN a place is selected in the Place_Filter, THE Filter_Model SHALL include a person who has at least one event among the Person_Events with the selected place or a Descendant_Place as event place, matched by place id, at any depth of the hierarchy (OQ-4, Resolved; OQ-8, accepted default).
6. THE Filter_Model SHALL NOT use residences (`ResidenceFact`) or `from_place` values to evaluate the Place_Filter (OQ-4, Resolved).
7. IF two places have the same name and different ids, THEN THE Filter_Model SHALL match only the selected place id and its Descendant_Places.
8. WHEN the Place_Filter is empty or the user clears the Place_Filter, THE Filter_Model SHALL apply no place restriction and SHALL count the Place_Filter as not an Active_Condition.
9. IF the place hierarchy contains a cycle, THEN THE Filter_Model SHALL still terminate and SHALL treat each place as a Descendant_Place at most once.
10. THE Filter_Model SHALL include events at the selected place itself and at all Descendant_Places at any depth, including a `church` or `cemetery` below the selected place, and SHALL NOT preserve the old parish name-equality behavior (OQ-4, Resolved).
11. IF the selected place id does not exist in the project, THEN THE Filter_Model SHALL include no person, SHALL keep the Place_Filter as an Active_Condition, and THE Sidebar SHALL show that entry with an indication that the place is missing (OQ-17, accepted default).

### Requirement 10: Dynamic event conditions

**User Story:** As a researcher, I want to build several event conditions, so that I find persons with specific, missing or doubtful events.

#### Acceptance Criteria

1. WHEN the user activates the add control on the Events and Places tab, THE Events and Places tab SHALL append one new Event_Condition with Condition_Type Has, event type All_Event_Types and all fields in the Neutral_State, up to a maximum of Maximum_Event_Conditions Event_Conditions.
2. IF the Events and Places tab already contains Maximum_Event_Conditions Event_Conditions, THEN THE Events and Places tab SHALL disable the add control and SHALL keep the existing Event_Conditions unchanged.
3. WHEN the user activates the remove control of an Event_Condition, THE Events and Places tab SHALL remove that Event_Condition only and SHALL keep the values of all other Event_Conditions unchanged.
4. THE Filter_Model SHALL combine all Event_Conditions with each other and with all other settings by AND.
5. THE Event_Condition SHALL provide a Condition_Type with exactly the values Has, Missing and Multiple.
6. THE Event_Condition SHALL provide an event type chosen from the event types of the application and from All_Event_Types.
7. WHERE the Condition_Type is Has, THE Event_Condition SHALL provide the fields from date, to date, place, source and, only for event type Death, cause of death.
8. WHILE the Condition_Type is Missing or Multiple, THE Event_Condition SHALL disable or hide the date, place, source and cause of death fields.
9. WHILE the Condition_Type is Missing or Multiple, THE Filter_Model SHALL ignore the values of the date, place, source and cause of death fields.
10. WHEN the user changes the Condition_Type or the event type, THE Event_Condition SHALL show only the fields that apply to the new combination within 200 ms.
11. THE Filter_Dialog SHALL take the event types from the existing event type definitions in `swedish_locale.py` and SHALL contain no separate hard-coded event type list.
12. THE Filter_Dialog SHALL include every event type that the existing definitions contain, among them `flytt`, `custom_individual_event` and `custom_family_event` (OQ-11, accepted default).
13. WHEN an Event_Condition has all fields in the Neutral_State and the Condition_Type is Has, THE Filter_Model SHALL treat the Event_Condition as Active and SHALL return only persons that have at least one event of the selected event type.
14. IF the user removes the last remaining Event_Condition, THEN THE Filter_Model SHALL apply no event filtering and SHALL return the same persons as when no Event_Condition was ever added.
15. WHERE the Condition_Type is Has, THE Event_Condition SHALL support a date range for every selectable event type, including Birth (Födelse), Death (Död), Marriage (Vigsel), every other event type and All_Event_Types, so that the date filter is generic and replaces the old event type checkboxes and the birth, death and marriage year ranges (OQ-3, Resolved).
16. THE event type list of an Event_Condition SHALL show the entry "Alla händelsetyper" first, followed by the event types in this fixed order (Swedish labels): Födelse, Dop, Förlovning, Vigsel, Död, Begravning, Flytt, Emigration, Immigration, Adoption, Adoption upphörde, Fosterhem, Fosterhem upphörde, Konfirmation, Välsignelse, Kremering, Examen, Folkräkning, Namnbyte, Pension, Testamente, Skilsmässa, Skilsmässoansökan, Första nattvarden, Anpassad individuell händelse, Anpassad familjehändelse. Event types that exist in the existing definitions or in the project data but are not in this list SHALL be shown after the whole list, in their existing order. This order SHALL be a display order only: it SHALL not change the order used elsewhere in the application except where criterion 17 applies it, SHALL not change which event types exist (still taken from the existing definitions, with no separate hard-coded event type list, and the fixed order keyed by the existing event type keys), and SHALL show each event type once (the requested list named "Förlovning" twice; it is shown once, at its third position).
17. THE fixed event type display order of criterion 16 SHALL also apply to the event type selector of the event editor (`ui/editors/event_editor.py`, filled from `ALL_EVENT_TYPES`) used for "Ny händelse" and for adding and editing an event, and to every other place in the application that offers a choice of event type (to be found during implementation), WITHOUT changing which event types exist, their keys or the stored data, and event types that are not in the list SHALL be shown after the listed ones in their existing order.

### Requirement 11: Event condition matching

**User Story:** As a researcher, I want all parts of one condition to hold for the same event, so that the result matches what I asked.

#### Acceptance Criteria

1. WHEN the Condition_Type is Has, THE Filter_Model SHALL include a person if at least one event of the person satisfies every requirement of the Event_Condition.
2. THE Filter_Model SHALL require that the event type, the date range, the place, the source requirement and the cause of death requirement of one Event_Condition are satisfied by the same single event, and SHALL NOT combine requirements that are satisfied only by different events of the person.
3. WHEN the Condition_Type is Missing, THE Filter_Model SHALL include a person who has zero Person_Events of the selected event type.
4. WHEN the Condition_Type is Multiple, THE Filter_Model SHALL include a person who has two or more distinct Person_Events of the selected event type, where distinct means events with different event identity, regardless of how many source references each event has.
5. WHEN several source references belong to one event, THE Filter_Model SHALL count that event exactly once for the Multiple condition.
6. WHEN the event type is All_Event_Types and the Condition_Type is Has, THE Filter_Model SHALL include a person if at least one event of any type satisfies the remaining requirements of the Event_Condition.
7. WHEN the event type is All_Event_Types and the Condition_Type is Missing, THE Filter_Model SHALL include a person who has zero Person_Events.
8. WHEN the event type is All_Event_Types and the Condition_Type is Multiple, THE Filter_Model SHALL include a person who has at least one event type that occurs in two or more distinct Person_Events.
9. WHEN a person has exactly two Person_Events, and the two events have different types, THE Filter_Model SHALL exclude the person from a Multiple condition with All_Event_Types.
10. WHEN two or more Event_Conditions are active, THE Filter_Model SHALL include a person only if every active Event_Condition is satisfied, and SHALL allow different events of the person to satisfy different Event_Conditions.
11. IF an event is reachable both through the participant list and through the `event_ids` of a family, THEN THE Filter_Model SHALL count that event exactly once.
12. WHEN a person has marriages (1) in 1825 in Uppsala without source, (2) in 1835 in Stockholm with source and (3) in 1845 in Uppsala with source, THE Filter_Model SHALL give these results for a Has marriage condition: dates 1830-1840 include the person; place Uppsala includes the person; source missing includes the person; dates 1830-1840 with place Uppsala exclude the person; dates 1830-1840 with source missing exclude the person; dates 1820-1830 with place Uppsala and source missing include the person; dates 1840-1850 with place Uppsala and source present include the person.
13. THE Filter_Model SHALL support each of these searches using only Event_Conditions and the other existing filter settings, without any dedicated filter for the search: born before a year and without a death event; a death event without cause; at least one event without source; at least one event without place; born within a county in a period; multiple birth events; a burial event and no death event; a marriage within a period that lacks a source.

### Requirement 12: Event date ranges

**User Story:** As a researcher, I want to restrict events to a period, so that I find events in the years I study.

#### Acceptance Criteria

1. THE Event_Condition SHALL provide an optional from date and an optional to date, each of which is either empty or holds one date.
2. WHEN neither the from date nor the to date has a value, THE Filter_Model SHALL apply no date restriction in the Event_Condition.
3. WHEN only the from date has a value, THE Filter_Model SHALL include an event only if the latest day of its Date_Bounds is on or after the from date, or is open.
4. WHEN only the to date has a value, THE Filter_Model SHALL include an event only if the earliest day of its Date_Bounds is on or before the to date, or is open.
5. WHEN both the from date and the to date have a value, THE Filter_Model SHALL include an event only if the span from the earliest to the latest day of its Date_Bounds overlaps the span from the from date to the to date, with both end days of each span counted as inside the span (OQ-2, Resolved).
6. THE Event_Condition SHALL reuse the existing date handling of `date_semantics.py` to read event dates.
7. THE Filter_Model SHALL evaluate every `DateValue` qualifier (`exact`, `about`, `estimated`, `calculated`, `before`, `after`, `between`, `from_to`, `from`, `to`, `interpreted`, `unparsed`), every precision (`day`, `month`, `year`, `approximate`) and both calendars (`gregorian`, `julian`) by the Date_Bounds of the event and the rule in criteria 3 to 5, with no qualifier-specific, precision-specific or calendar-specific exceptions (OQ-2, Resolved).
8. IF the date of an event is missing, THEN THE Filter_Model SHALL exclude the event from an Event_Condition that has a from date or a to date (OQ-2, Resolved).
9. IF the Date_Bounds of an event are not known, THEN THE Filter_Model SHALL exclude the event from an Event_Condition that has a from date or a to date (OQ-2, Resolved).
10. WHEN the Date_Bounds of an event have one known bound and one open bound, THE Filter_Model SHALL treat the open bound as earlier than every from date and later than every to date (OQ-2, Resolved).
11. WHEN the user presses OK or Apply and the from date is later than the to date, THE Filter_Dialog SHALL show a message that names the Event_Condition and states that the from date is later than the to date, SHALL keep the Filter_Dialog open, and SHALL leave the Applied_State unchanged (OQ-3, date input format: accepted default).
12. WHEN the user presses OK or Apply and a from date or a to date holds text that the date input cannot read, THE Filter_Dialog SHALL show a message that names the field and states that the date cannot be read, SHALL keep the Filter_Dialog open, and SHALL leave the Applied_State unchanged (OQ-3, date input format: accepted default).
13. THE Event_Condition SHALL reuse an existing date input component, or a component extracted from the event editor, so that no date parser is duplicated (see OQ-20).
14. WHERE a from date has year precision or month precision, THE Filter_Model SHALL use the first day of that year or month as the from date, and WHERE a to date has year precision or month precision, THE Filter_Model SHALL use the last day of that year or month as the to date (OQ-2, Resolved).
15. WHEN the from date is equal to the to date, THE Filter_Dialog SHALL accept the Event_Condition as valid and THE Filter_Model SHALL apply criterion 5 to that single day.

### Requirement 13: Event place filter

**User Story:** As a researcher, I want to ask whether an event has a place, lacks one, or has a given place, so that I find missing and specific places.

#### Acceptance Criteria

1. THE Event_Condition SHALL provide a place setting with exactly four Place_Options: Empty, Has place, Missing place and Specific place.
2. THE Event_Condition SHALL set the place setting to Empty by default when a new Event_Condition is created.
3. WHEN the place setting is Empty, THE Filter_Model SHALL apply no place restriction in the Event_Condition, so that every event passes the place part of the Event_Condition regardless of whether it has a place.
4. WHEN the place setting is Has place, THE Filter_Model SHALL include only events whose place id is set.
5. WHEN the place setting is Missing place, THE Filter_Model SHALL include only events whose place id is unset, where unset means null or an empty value.
6. WHEN the place setting is Specific place and a place is selected, THE Filter_Model SHALL include only events whose place id equals the selected place id or equals the place id of a Descendant_Place of the selected place, at any depth of the place hierarchy.
7. WHEN the place setting is Specific place, THE Filter_Model SHALL compare places by place id and not by place name.
8. IF the place setting is Specific place and no place is selected, THEN THE Filter_Model SHALL apply no place restriction in the Event_Condition.
9. THE Event_Condition SHALL implement Has place and Missing place as filter-specific options and SHALL NOT register them as places in the place hierarchy or in the Project_Data.
10. THE Event_Condition SHALL use the Place_Selector, the same selector as the Place_Filter and as the place of an event in the event editor, extended with the filter-specific options Has place and Missing place, and the Place_Selector SHALL keep its behavior in every other place where it is used, including the "(ingen plats)" entry.
11. IF the place id of an event refers to a place that does not exist, THEN THE Filter_Model SHALL include the event for Has place, SHALL exclude it for Missing place, and SHALL exclude it for every Specific place.
12. WHEN the place setting is Specific place, THE Event_Condition SHALL let the user pick an existing place from the Place_Selector and SHALL provide no free-text or partial-name matching (OQ-4, Resolved).

### Requirement 14: Event sources

**User Story:** As a researcher, I want to find events with or without sources, so that I find what needs documentation.

#### Acceptance Criteria

1. THE Event_Condition SHALL provide a source setting with exactly three options, All, Has source and Missing source, and SHALL set All as the value of a newly created Event_Condition.
2. WHEN the source setting is All, THE Filter_Model SHALL apply no source restriction in the Event_Condition, so that events with zero, one or more associated sources all pass the source restriction.
3. WHEN the source setting is Has source, THE Filter_Model SHALL accept an event only if `event_citations.py` returns at least one citation for that event in any of the four citation locations (event, date, place, from-place) (OQ-9, Resolved).
4. WHEN the source setting is Missing source, THE Filter_Model SHALL accept an event only if `event_citations.py` returns zero citations for that event in all four citation locations (event, date, place, from-place) (OQ-9, Resolved).
5. WHEN the source setting is Has source, THE Filter_Model SHALL count an event with a citation only in its date, place or from-place, and none at the event level, as having a source (OQ-9, Resolved).
6. THE Filter_Model SHALL read the sources of an event through the existing reader `event_citations.py` and SHALL not read `source_refs` of the event, its date or its places directly.
7. THE Filter_Model SHALL evaluate the source setting for each event using only the citations returned for that event, so that sources of the person and of other events of the same person do not change the result.
8. IF a citation of an event refers to a source id that does not exist in the project, THEN THE Filter_Model SHALL still count that citation as an associated source of the event and SHALL not raise an error (OQ-9, Resolved).

### Requirement 15: Cause of death

**User Story:** As a researcher, I want to find deaths with or without a registered cause, so that I complete death records.

#### Acceptance Criteria

1. WHILE the selected event type is Death and the Condition_Type is Has, THE Event_Condition SHALL show the cause of death setting.
2. WHILE the selected event type is not Death, THE Event_Condition SHALL hide the cause of death setting and THE Filter_Model SHALL ignore it.
3. THE Event_Condition SHALL provide the cause of death options All, Has cause of death, Missing cause of death and Specific cause of death, with All as default.
4. WHEN the cause of death option is All, THE Filter_Model SHALL apply no cause of death restriction.
5. WHEN the cause of death option is Has cause of death, THE Filter_Model SHALL accept a death event only if its `Event.cause_of_death` is neither null nor empty after trimming whitespace, and SHALL evaluate this on the same death event that is checked against the other requirements of the Event_Condition (OQ-26, Resolved).
6. WHEN the cause of death option is Missing cause of death, THE Filter_Model SHALL accept a death event only if its `Event.cause_of_death` is null or empty after trimming whitespace, and SHALL evaluate this on the same death event that is checked against the other requirements of the Event_Condition, so that a person with one death event with a cause and one without a cause matches (OQ-26, Resolved).
7. IF the person has no death event, THEN THE Filter_Model SHALL exclude the person when the cause of death option is Has cause of death, Missing cause of death or Specific cause of death.
8. WHEN the cause of death option is Specific cause of death, THE Event_Condition SHALL show a text input that accepts 1 to 200 characters and is empty by default.
9. WHEN the cause of death option is Specific cause of death and the text input, after trimming whitespace, contains 1 or more characters, THE Filter_Model SHALL accept a death event only if its `Event.cause_of_death` contains the trimmed text as a case-insensitive substring, and SHALL evaluate this on the same death event that is checked against the other requirements of the Event_Condition (OQ-26, Resolved).
10. WHEN the cause of death option is Specific cause of death and the text input is empty or contains only whitespace, THE Filter_Model SHALL apply no cause of death restriction.
11. WHEN the Condition_Type is Missing or Multiple, THE Filter_Model SHALL not apply the cause of death setting and THE Event_Condition SHALL hide it.
12. THE Filter_Model SHALL read the cause of death from `Event.cause_of_death`.
13. IF the event type is All_Event_Types, THEN THE Event_Condition SHALL hide the cause of death setting and THE Filter_Model SHALL ignore it.

### Requirement 16: Relationship filters

**User Story:** As a researcher, I want to find persons with missing relatives, so that I plan research on incomplete families.

#### Acceptance Criteria

1. THE Relationships tab SHALL provide the setting "Biological Parents" with the options All, Has both, Missing exactly one, Missing at least one and Missing both, with All as default.
2. WHEN a person has two or more distinct Biological_Parents, THE Filter_Model SHALL include the person for Has both and SHALL exclude the person for Missing exactly one, Missing at least one and Missing both (OQ-12, Resolved).
3. WHEN a person has exactly one distinct Biological_Parent, THE Filter_Model SHALL include the person for Missing exactly one and Missing at least one and SHALL exclude the person for Has both and Missing both.
4. WHEN a person has no Biological_Parent, THE Filter_Model SHALL include the person for Missing at least one and Missing both and SHALL exclude the person for Has both and Missing exactly one.
5. THE Filter_Model SHALL count each distinct person once as Biological_Parent, SHALL not count a `ParentChildLink` with `parent_id` equal to `None` as a parent, and SHALL ignore adoptive, foster and all other non-biological parents in the Biological Parents setting (OQ-12, Resolved).
6. THE Relationships tab SHALL provide the settings Children and Partners, each with the options All, Has and Missing, and the setting Siblings with the options All ("Alla"), Has biological ("Har biologiska"), Has biological, adoptive and/or foster ("Har biologiska, adoptiv och/eller foster") and Missing ("Saknar"), with All as default for each setting; the internal option keys of the Siblings setting SHALL be `"all"`, `"has_biological"`, `"has"` and `"missing"`.
7. WHEN the Children setting is Has, THE Filter_Model SHALL include persons that have at least one child of any parentage type, and WHEN the setting is Missing, THE Filter_Model SHALL include persons that have no child (OQ-13, accepted default).
8. WHEN the Partners setting is Has, THE Filter_Model SHALL include persons that are partner in at least one `Family` with at least one other partner, and WHEN the setting is Missing, THE Filter_Model SHALL include persons that have no such `Family`, regardless of children and event data (OQ-13, accepted default).
9. WHEN the Siblings setting is Has biological, adoptive and/or foster (key `"has"`, the former Has option with an unchanged meaning), THE Filter_Model SHALL include persons that share at least one parent of any parentage type with at least one other person, counting full siblings and half-siblings and excluding the person itself, and WHEN the setting is Missing, THE Filter_Model SHALL include persons that have no such sibling (OQ-13, Resolved).
10. THE Filter_Model SHALL take the relationships from the existing relationship data (`Family`, `FamilyPartner`, `ParentChildLink`) and SHALL reuse existing relationship functionality, according to OQ-12 and OQ-13.
11. WHEN a setting in this requirement is All, THE Filter_Model SHALL apply no restriction for that setting.
12. THE Filter_Model SHALL determine Biological_Parents only from `ParentChildLink` records with `parentage_type` equal to `biological`, and a child listed in a `Family` without an explicit `ParentChildLink` SHALL NOT count as biologically linked to the partners of that `Family` (OQ-12, Resolved).
13. WHEN the Siblings setting is Has biological (key "has_biological"), THE Filter_Model SHALL include persons that have at least one sibling, full or half, with whom the person shares at least one parent through ParentChildLink records with parentage_type equal to iological on both sides, so that the shared parent is a Biological_Parent of the person and of the sibling, excluding the person itself (OQ-13, Resolved).

### Requirement 17: Ancestor and descendant filters

**User Story:** As a researcher, I want to restrict the list to a family branch, so that I research one line.

#### Acceptance Criteria

1. THE Relationships tab SHALL provide the Ancestor_Filter with a person selector, the checkbox "Include adoptive relationships" and the checkbox "Include foster relationships".
2. THE Relationships tab SHALL provide the Descendant_Filter with a person selector and the same two checkboxes.
3. WHEN the Filter_Dialog is opened without a stored filter state, THE Filter_Dialog SHALL show both checkboxes of each filter unchecked and no person selected.
4. WHEN a person is selected in the Ancestor_Filter, THE Filter_Model SHALL include the selected person and every person reachable from the selected person by following parent relationships upward, over an unlimited number of generations.
5. WHEN a person is selected in the Descendant_Filter, THE Filter_Model SHALL include the selected person and every person reachable from the selected person by following child relationships downward, over an unlimited number of generations.
6. WHILE neither checkbox of a filter is checked, THE Filter_Model SHALL follow only biological parent-child relationships for that filter.
7. WHERE "Include adoptive relationships" is checked, THE Filter_Model SHALL follow adoptive parent-child relationships in addition to the relationships already followed, for that filter only.
8. WHERE "Include foster relationships" is checked, THE Filter_Model SHALL follow foster parent-child relationships in addition to the relationships already followed, for that filter only.
9. THE Filter_Model SHALL evaluate the two checkboxes of one filter independently of each other, so that each of the four checkbox combinations yields the relationship types stated in criteria 6 to 8.
10. WHILE the Ancestor_Filter and the Descendant_Filter are both active, THE Filter_Model SHALL include only persons that satisfy both filters (logical AND).
11. WHILE other Active_Conditions are set, THE Filter_Model SHALL include the selected person of an Ancestor_Filter or Descendant_Filter only if that person also satisfies all other Active_Conditions.
12. THE Filter_Model SHALL include each person at most once in the result.
13. IF the Project_Data contains pedigree collapse, several paths to one person or a circular relationship, THEN THE Filter_Model SHALL terminate and SHALL return the same set of persons as a traversal that visits each person once.
14. THE Filter_Model SHALL treat relationship types other than biological, adoptive and foster according to OQ-14.
15. IF the selected person of a filter no longer exists in the Project_Data, THEN THE Filter_Model SHALL treat the filter as an Active_Condition that matches no person, SHALL keep the filter's other settings unchanged, and THE Filter_Dialog SHALL show a text stating that the condition refers to a missing person (OQ-17, accepted default).
16. THE person selectors of the Ancestor_Filter, Descendant_Filter and DNA_Match_Filter SHALL show persons in the same way as the standard person selectors of the application, that is the name followed by birth and death years, for example "Anders Andersson (1870–1943)" and "Anders Andersson (1808–)", and SHALL never show an internal person id such as "person_16" in the list or in the field; persons with the same name and no years SHALL be shown as the standard selector shows them.

### Requirement 18: DNA and Clusters tab filters

**User Story:** As a researcher, I want to find persons with DNA profiles and DNA matches, so that I focus on DNA-based research.

#### Acceptance Criteria

1. THE DNA_Clusters_Tab SHALL provide a profile setting with the options All, Has DNA profile and Missing DNA profile, with All as the default and as the Neutral_State.
2. WHEN the profile setting is Has DNA profile, THE Filter_Model SHALL include exactly the persons with at least one `DnaProfile`.
3. WHEN the profile setting is Missing DNA profile, THE Filter_Model SHALL include exactly the persons with zero `DnaProfile`.
4. THE DNA_Clusters_Tab SHALL provide the DNA_Match_Filter with a person selector that has no person selected by default, and no selection SHALL be the Neutral_State of the DNA_Match_Filter.
5. THE DNA_Match_Filter SHALL offer only persons with at least one `DnaProfile` for selection.
6. WHEN a person is selected in the DNA_Match_Filter, THE Filter_Model SHALL include the selected person and every other person that has a `DnaProfile` in a `DnaMatch` with any `DnaProfile` of the selected person.
7. WHEN the Filter_Model evaluates a `DnaMatch`, THE Filter_Model SHALL treat the match as a match of the selected person whether the profile of the selected person is stored as `profile1_id` or as `profile2_id`.
8. WHEN the selected person has several `DnaProfile` entries, THE Filter_Model SHALL accept a `DnaMatch` against any one of them.
9. THE Filter_Model SHALL include each person at most once, also when the person has several `DnaProfile` entries or several `DnaMatch` entries against the selected person.
10. WHILE a person is selected in the DNA_Match_Filter, THE Filter_Model SHALL include the selected person only if the selected person also satisfies every other Active_Condition.
11. IF a person is selected in the DNA_Match_Filter and has no `DnaMatch`, THEN THE Filter_Model SHALL include only the selected person, provided that person satisfies every other Active_Condition.
12. THE DNA_Clusters_Tab SHALL not show a list of the `DnaProfile` entries of the selected person.
13. THE Filter_Dialog SHALL provide no filter on clusters, triangulation, chromosomes or shared amounts, except the existing Cluster_Filter (OQ-3, Resolved).
14. THE DNA_Clusters_Tab SHALL provide the Cluster_Filter, the existing cluster name filter, with the same matching behavior as the current FilterDialog (case-insensitive substring over cluster names) and the same cluster name autocomplete suggestions for the same typed input.
15. WHEN the Cluster_Filter has text after trimming whitespace, THE Filter_Model SHALL count the Cluster_Filter as one Active_Condition belonging to the DNA_Clusters_Tab, and WHEN the text is empty, THE Filter_Model SHALL apply no cluster restriction.
16. THE person selector of the DNA_Match_Filter SHALL show persons as specified in Requirement 17.16 (name with birth and death years, no internal person ids), while offering only persons with at least one `DnaProfile` as in criterion 5.
17. WHEN the user chooses "Filtrera på DNA-träffar" in the person context menu for a person with at least one `DnaProfile`, THE Person_List_Panel SHALL replace the whole Applied_State with a neutral Filter_Model whose DNA_Match_Filter is the right-clicked person, apply it as in Requirement 6 criteria 13 and 14, and make that person the selected person (OQ-16, Resolved).
18. WHEN the user chooses "Filtrera på DNA-träffar" for a person without a `DnaProfile`, THE Person_List_Panel SHALL show the message "Personen har inga DNA-profiler registrerade." and SHALL leave the Applied_State, the Edited_State and the displayed list unchanged.
19. WHEN the Filter_Dialog is open or is opened after the action of criterion 17, THE Filter_Dialog SHALL show "DNA-träff med: <name (years)>" in the DNA_Clusters_Tab and in the Sidebar, and the condition SHALL be editable and removable like any other Active_Condition.
20. WHEN the action of criterion 17 is applied, THE Person_List_Panel SHALL show the result as the selected person plus every person with a `DnaMatch` against any `DnaProfile` of that person.

### Requirement 19: Research case filters

**User Story:** As a researcher, I want the research case filters unchanged, so that my existing workflow keeps working.

#### Acceptance Criteria

1. THE Research Cases tab SHALL provide exactly three selectors, Cases, Status and Actions, with the same options, labels and default values as before this change. Cases offers "Alla personer" (default), "Har forskningsärenden" and "Saknar forskningsärenden". Status offers "Alla statusar" (default), "Minst ett ej avslutat ärende" and "Enbart avslutade ärenden". Actions offers "Alla åtgärder" (default), "Minst en ej genomförd åtgärd", "Minst en genomförd åtgärd" and "Inga forskningsåtgärder".
2. THE Filter_Model SHALL evaluate the Cases, Status and Actions selectors for each person with the same result as `person_matches_research_filter` for every combination of the 3 × 3 × 4 = 36 selector values.
3. THE Filter_Model SHALL count only research cases linked directly to the person (entity type "person" and the person's id) when evaluating the research selectors.
4. WHEN Status and Actions are both set to a value other than their first option, THE Filter_Model SHALL match a person only if at least one single research case satisfies both the Status condition and the Actions condition.
5. WHEN the Cases selector is set to "Saknar forskningsärenden", THE Research Cases tab SHALL set the Status and Actions selectors to their first option ("Alla statusar", "Alla åtgärder") and disable both, with the tooltip "Gäller inte personer som saknar forskningsärenden." on each.
6. WHEN the Cases selector is changed from "Saknar forskningsärenden" to another option, THE Research Cases tab SHALL enable the Status and Actions selectors and remove the tooltip.
7. THE Research Cases tab SHALL provide no research case filter option beyond those listed in criterion 1.
8. WHEN a Research Cases selector holds a value other than its first option, THE Filter_Model SHALL include that selector as an Active_Condition in the Sidebar and in the counts. IF all three selectors hold their first option, THEN THE Filter_Model SHALL show no research case condition in the Sidebar and SHALL apply no research case filtering.
9. WHEN the user removes a research case condition in the Sidebar, THE Filter_Dialog SHALL reset the corresponding selector to its first option and SHALL apply the enable and disable behavior of criteria 5 and 6 to the resulting Cases value.
10. IF no research index is available, THEN THE Filter_Model SHALL treat every person as having no research cases, so that "Saknar forskningsärenden" and "Alla personer" (with Status and Actions at their first option) match every person, and every other selector combination matches no person.

### Requirement 20: Main window integration

**User Story:** As a researcher, I want the main window to keep working as before, so that the new filter feels like an improvement and not a change of habits.

#### Acceptance Criteria

1. THE Person_List_Panel SHALL keep the "Filter..." button that opens the Filter_Dialog.
2. WHILE the Applied_State has at least one Active_Condition, THE Person_List_Panel SHALL show the "Filter..." button in a visibly different state from the state it has while the Applied_State has no Active_Conditions (bold button text or a marker in the button text, as confirmed in OQ-19), so that a tester can tell the two states apart without opening the Filter_Dialog.
3. WHILE the Applied_State has no Active_Conditions, THE Person_List_Panel SHALL show the "Filter..." button without the filter-active indication.
4. THE Person_List_Panel SHALL keep the person counter in the format "Antal personer: N" in the all-persons view, and "Antal personer: N (M)" in the filtered view, where N is the total number of persons in the Project_Data and M is the number of persons that match the Applied_State.
5. THE Person_List_Panel SHALL keep the toggle between the all-persons view and the filtered view, with the texts "Visa filtrerade" and "Visa alla" unchanged.
6. WHEN the user switches to the all-persons view, THE Person_List_Panel SHALL keep the Applied_State unchanged and SHALL show all N persons.
7. WHEN the user switches back to the filtered view, THE Person_List_Panel SHALL show exactly the persons that match the Applied_State and SHALL update M in the person counter.
8. THE Person_List_Panel SHALL provide no separate "clear all" button.
9. WHEN the Project_Data changes while the filtered view is showing, THE Person_List_Panel SHALL re-evaluate the Applied_State on the Project_Data including unsaved changes, and SHALL update the list and M in the person counter.
10. WHEN the user chooses a Context_Filter_Action, THE Person_List_Panel SHALL replace the whole Applied_State with a neutral Filter_Model containing only the DNA_Match_Filter (Requirement 18.17) or only the Source_Filter (Requirement 26.6) respectively, show the filtered view with the button text "Filter... ✓" and the counter "Antal personer: N (M)", and SHALL use no filter on a fixed person-id set outside the Filter_Model (OQ-16, Resolved).
11. THE Person_List_Panel SHALL keep the ancestor and descendant dots and the lineage of the main person unchanged.
12. THE Person_List_Panel SHALL show the filter-active indication on the "Filter..." button without a count of Active_Conditions.
13. WHEN a project is opened, created or closed, including a project that is loaded while another project is open, THE Person_List_Panel SHALL reset the Applied_State and the Edited_State of the Filter_Dialog to the Neutral_State, show all persons of the Project_Data in the person list, and remove the filter-active indication from the "Filter..." button (OQ-28, Resolved).
14. WHEN the Person_List_Panel refreshes after an edit of the Project_Data, THE Person_List_Panel SHALL keep the Applied_State unchanged.
15. WHEN the user switches to the all-persons view and back after a Context_Filter_Action, THE Person_List_Panel SHALL keep the Applied_State unchanged, as for every other filter.

### Requirement 21: Preservation of existing functionality

**User Story:** As a researcher, I want no existing filter to disappear unannounced, so that nothing I rely on is lost.

#### Acceptance Criteria

1. THE Filter_Dialog SHALL preserve every filter function of the current FilterDialog that this specification does not explicitly remove, so that each preserved function accepts the same input and returns the same set of persons as before for 100% of the existing filter test cases.
2. THE Filter_Dialog SHALL keep the title, given name, surname and occupation filters with their current matching behavior, where current matching behavior is the result produced by the existing `filter_persons` function for the same input, except for the documented difference in the treatment of the asterisk `*` in the Given names field (Requirement 7 criteria 2, 11 and 13, OQ-27, Resolved).
3. THE Filter_Dialog SHALL replace the event type checkboxes and the birth, death and marriage year ranges with Event_Conditions (Requirements 10 to 12), where each Event_Condition with a chosen event type and a date range is the documented equivalent of the old filter for that event type, and SHALL keep the DNA cluster filter as the Cluster_Filter on the DNA_Clusters_Tab (OQ-3, Resolved).
4. THE Filter_Dialog SHALL keep, in the Cluster_Filter, the cluster name autocomplete, offering the same suggestions as the current FilterDialog for the same typed input.
5. WHEN the existing automated tests of the person list filter are run, THE Filter_Dialog SHALL pass them without modification for every function that OQ-3 and OQ-4 (both Resolved) keep as preserved.
6. IF an existing automated test must change because a function is removed or replaced, THEN THE specification SHALL list that test together with the OQ-3 or OQ-4 decision (both Resolved) that allows the change, and no test SHALL change without such a listed decision.
7. THE Filter_Dialog SHALL need no backward compatibility with the existing internal APIs `FilterCriteria`, `filter_persons` and `FilterDialog.filter_applied`, so that these APIs may be renamed, changed or removed without a compatibility layer.
8. THE Filter_Dialog SHALL keep the matching behavior of the name, title and occupation filters (case-insensitive substring) with the single documented difference that the asterisk `*` is removed from the Given names search text and from the stored given names before matching, where the old filter matched an asterisk in the search text literally and therefore matched no person (OQ-27, Resolved).

### Requirement 22: Performance

**User Story:** As a researcher with a large project, I want filtering to stay responsive, so that I can use it on thousands of persons.

#### Acceptance Criteria

1. WHEN the user applies a filter, THE Filter_Model SHALL evaluate the Applied_State exactly once for that apply action.
2. WHEN the Project_Data changes while the filtered view is showing, THE Filter_Model SHALL evaluate the Applied_State exactly once for that change.
3. WHEN the user switches to the filtered view, THE Filter_Model SHALL evaluate the Applied_State exactly once for that switch.
4. WHEN the user changes a field in the Filter_Dialog without applying, THE Filter_Model SHALL perform zero evaluations of the filter.
5. WHEN the Filter_Model performs one evaluation, THE Filter_Model SHALL compute each distinct relationship traversal and each distinct place hierarchy expansion at most once during that evaluation.
6. WHERE a cache or a precomputed structure is used, THE Filter_Model SHALL return the same result as an evaluation without the cache or precomputed structure, including for unsaved changes to the Project_Data.
7. WHERE a performance measure is added, THE implementation SHALL include a recorded measurement showing that the targeted code path is a bottleneck before the measure is added.
8. THE Filter_Model SHALL produce correct results without requiring a persistent index to be created, stored or maintained by the user.
9. WHEN a performance measure is added, THE existing test suite SHALL pass with no test removed or weakened to make it pass.
10. WHEN the test suite runs the performance test, THE test suite SHALL use a project with at least 3,500 persons and 16,000 events, and SHALL apply a filter with at least 3 Event_Conditions, one Ancestor_Filter and one Descendant_Filter.
11. WHEN the performance test completes, THE test suite SHALL record the measured evaluation time in milliseconds, and SHALL fail the test IF the measured time exceeds the time limit set in the design.

### Requirement 23: Data integrity and architecture

**User Story:** As a researcher, I want filtering to be read-only and testable, so that my data is safe and the filter is correct.

#### Acceptance Criteria

1. WHEN the Filter_Model evaluates a filter, THE Filter_Model SHALL leave every field of the Project_Data identical to its value before evaluation, and SHALL NOT set the project's modified (unsaved) indicator.
2. WHEN the Filter_Model evaluates a filter, THE Filter_Model SHALL evaluate it against the current in-memory Project_Data, including changes not yet saved to the project file.
3. WHEN a project file is saved while a filter is active or while the Filter_Dialog is open, THE Filter_Model SHALL NOT write any filter state to the project file, and SHALL NOT change the storage format or the format version of the project file.
4. THE Filter_Model SHALL NOT import any Qt module, so that the filtering logic can be tested by automated tests without instantiating the Filter_Dialog or a QApplication.
5. THE Filter_Dialog SHALL implement the logic of each tab in exactly one widget class per tab, and no tab's logic SHALL be implemented in more than one class.
6. THE Filter_Dialog SHALL follow the architecture, naming, docstring and Swedish labeling conventions of the existing code, so that all user-visible labels are in Swedish and every new public class and method has a docstring in the style of the existing code.
7. THE Filter_Dialog SHALL reuse the existing person selector, place selector, date input handling, relationship functionality, DNA profile and match handling, research case filtering, window geometry persistence, application settings persistence and person list integration, wherever the OQ decisions allow, and SHALL NOT introduce a second implementation of any of these.
8. IF a person or place selected in the Edited_State no longer exists in the Project_Data, THEN THE Filter_Dialog SHALL display the condition as unresolved (see OQ-17), SHALL retain the condition in the Edited_State, SHALL keep all dialog controls enabled, and SHALL NOT raise an unhandled error or close the dialog.

### Requirement 24: Labels and localisation

**User Story:** As a Swedish-speaking researcher, I want every label in Swedish like the rest of the application, so that the dialog feels consistent.

#### Acceptance Criteria

1. THE Filter_Dialog SHALL show every label, option, message and tooltip in Swedish, using the same terminology as the existing labels of the application, with no English text visible in any dialog state (default, with active filters, with validation errors, with an empty result).
2. THE Filter_Dialog SHALL take the labels of events, sexes, parentage types and place types from `swedish_locale.py` where a label exists there, and SHALL show the identical text that the rest of the application shows for the same item.
3. IF no label exists in `swedish_locale.py` for an event, sex, parentage type or place type, THEN THE Filter_Dialog SHALL show a Swedish label defined in the final label table of the design, and SHALL NOT show the raw English or internal identifier.
4. THE specification SHALL treat the English labels in this document as descriptive only, and THE design SHALL include a table of the final Swedish labels covering 100% of the labels, options, messages and tooltips of the Filter_Dialog, for review (OQ-19).
5. WHEN a Swedish label contains the characters å, ä or ö, THE Filter_Dialog SHALL display them correctly, with no replacement or garbled characters.

### Requirement 25: Test coverage

**User Story:** As a maintainer, I want the behavior covered by tests, so that regressions are found.

#### Acceptance Criteria

1. THE test suite SHALL contain at least one automated test for each of these General tab items, and every test SHALL pass: empty and whitespace-only fields, case-insensitive substring matching, each gender option (All, Male, Female, Other, Unknown), matching notes of the person only, existing name filtering, and AND combination of fields.
2. THE test suite SHALL contain at least one automated test for each of these Events and Places items, and every test SHALL pass: Has, Missing and Multiple, multiple sources on one event, All_Event_Types, several simultaneous Event_Conditions, inclusive range boundaries, open-ended ranges (only from, only to), invalid ranges, each date representation of OQ-2, Has, Missing and Specific place, Descendant_Places, identical place names with different ids, Has and Missing source, Has and Missing cause of death, case-insensitive cause of death text, ignored hidden fields, same-event matching, and the marriage example of Requirement 11.
3. THE test suite SHALL contain at least one automated test for each of these Relationships items, and every test SHALL pass: every option of Biological Parents, adoptive and foster parents not counting as biological, Children, Partners, Siblings including half-siblings and the Has biological option versus the any-type Has option, traversal over at least 3 generations, inclusion of the starting person, independent checkboxes, combining ancestors and descendants, pedigree collapse, multiple paths to the same person, duplicates, and circular relationships (which SHALL terminate without error).
4. THE test suite SHALL contain at least one automated test for each of these DNA and Clusters items, and every test SHALL pass: the Cluster_Filter with its autocomplete, profile existence, matches against the selected person, selection limited to persons with profiles, a person with several profiles, both match directions, inclusion of the selected person, no duplicate persons in the result, and combination with another tab.
5. THE test suite SHALL contain regression tests that verify that every existing Research Cases option, dependency and behavior gives the same result as before the change.
6. THE test suite SHALL contain at least one automated test for each of these combinations, and every test SHALL pass: ancestors of a person who lacks a birth event; ancestors who lack at least one biological parent; descendants of a person with a DNA match against another selected person; born in a period with a birth event that lacks a source; occupation with a death event with a given cause; a family branch with Research Cases filters; a marriage in a period and place that lacks a source.
7. THE test suite SHALL contain at least one automated test for each of these Filter_Dialog items, and every test SHALL pass: settings kept across tab switches, Sidebar content, Total_Count and Tab_Counts, a click on a Sidebar entry opening its tab, remove, clear all, adding and removing Event_Conditions, field visibility per Condition_Type and per event type, constant dialog size across tabs, adjustable split, and geometry and split saved, restored and kept after Cancel.
8. THE test suite SHALL contain at least one automated test for each of these apply and cancel items, and every test SHALL pass: edits leaving the displayed list unchanged until applied, OK, Apply, Cancel, the close button, Cancel after Apply restoring the Applied_State, clear all, the toggle between views, and filtering on unsaved data.
9. THE test suite SHALL contain a test that verifies that running the Filter_Model leaves the Project_Data equal to its state before the run, and a test that verifies that a filter applied after a data change returns results based on the changed data.
10. THE test suite SHALL include a Hypothesis property test that, for at least 100 generated valid width split values, verifies that `restore(save(x))` equals `x`.
11. THE test suite SHALL use Hypothesis property-based tests, as the existing tests do, for the pure matching logic, and example-based tests for Qt widgets.
12. THE test suite SHALL contain at least one automated test for each of these Requirement 26 and Context_Filter_Action items, and every test SHALL pass: Source_Filter equal to `compute_usage_stats` person ids, unknown source id, Sidebar entry truncation and tooltip, source selector refresh, both Context_Filter_Actions replacing the Applied_State, a person without DNA profile changing nothing, "Visa alla" keeping the applied model, and reset on project open.

### Requirement 26: Source filter

**User Story:** As a researcher, I want to filter the person list on a source, so that I see every person that a source is used for.

#### Acceptance Criteria

1. THE Events and Places tab SHALL provide the Source_Filter with a source selector (`SearchComboBox`) that lists the sources by title, shows the placeholder "— Välj källa —", and has no source selected by default.
2. THE Filter_Model SHALL treat no selected source (None) as the Neutral_State of the Source_Filter and a selected source id as one Active_Condition on the Events and Places tab.
3. WHEN a source is selected in the Source_Filter, THE Filter_Model SHALL include exactly the persons that `compute_usage_stats(source_id, events, residences).person_ids` reports for that source, evaluated once per evaluation, and SHALL NOT reimplement that computation.
4. IF the selected source id does not exist in the Project_Data, THEN THE Filter_Model SHALL include no person, SHALL keep the Source_Filter as an Active_Condition, and THE Filter_Dialog SHALL show the source as "(okänd källa)" without clearing the stored id.
5. WHEN the Project_Data sources change, THE Filter_Dialog SHALL refresh the source selector through `set_project_data` and keep the selected source id.
6. WHEN the user chooses "Filtrera källans personer" in the Källredigerare, THE Person_List_Panel SHALL replace the whole Applied_State with a neutral Filter_Model whose Source_Filter is that source id, and apply it (Requirement 20.10).
7. THE Sidebar SHALL describe the Source_Filter as "Källa: <title>", shorten the title to about 60 characters with "…" so that the entry stays at most 100 characters, and show the full title as tooltip of the entry.
8. WHEN the user clears the Source_Filter in the selector or removes it in the Sidebar, THE Filter_Model SHALL set the Source_Filter to None and leave all other settings unchanged.

## Scope Limitations

The specification does not cover, and the implementation SHALL not add without approval: life status registration or derivation, a Data Quality tab, Has or Missing options for Title, Occupation and Notes, saved filter profiles, logical OR, advanced grouping, an automatic result count or result preview, automatic list updates while editing, a "clear current tab" function, persistence of the last active tab, a filter count on the main window button, a display of the DNA profiles of the selected person, new research case filter options, changes to the person counter, changes to the behavior of the toggle between all and filtered view, filtering on the last modified time, advanced DNA filters (clusters filtering beyond the existing cluster name filter, triangulation, chromosomes, shared amounts), a change of the storage solution, and mandatory indexes.

## Open Questions

Each question states what the code shows, the options, and either the decision ("Resolved") or the recommended default that the requirements use ("Accepted default, may be revisited"). The design can proceed on this basis.

### OQ-1: Version number

**Status: Resolved.** 0.4.0 is the application (program) version. The project file format does not change.

The starter says "before version 0.3.0". `pyproject.toml` has version 0.3.2, a spec `release-0-3-2` exists, and `data-integrity-0-3-0` describes 0.3.0 as a past release. The project file format is "0.5", and `date_semantics.py` mentions "0.4 files", which means format 0.4 and may be confused with release 0.4.0.
Question (original): Is 0.4.0 the application release and is "before 0.3.0" a leftover from an older text? Recommended: yes, target application version 0.4.0 and no change of file format (Requirement 23.3).

### OQ-2: Date representations against filter boundaries

**Status: Resolved.** Overlap rule (a) is confirmed: a date matches if it can fall in the range. Missing and unknown dates never match when a bound is set. Year and month input bounds expand to the first and last day of that year or month.

The model has twelve qualifiers, four precisions, two calendars, missing dates and unparsed dates. `date_bounds()` gives an earliest and a latest day, open bounds for `before`, `after`, `from` and `to`, and unknown bounds for `unparsed`, malformed values and Julian dates in 1700-02 to 1712-02. The current year filter instead uses `display_year()`, which accepts only `exact` and `about` dates, so a `between` date shows as "?" and never matches a bound.
Options for a date with bounds [e, l] and a filter [from, to]:
(a) Overlap: match if the date can fall in the range (e ≤ to and l ≥ from). Year-only 1835 matches from 1835-06-01.
(b) Containment: match only if the date lies fully in the range. Year-only 1835 does not match from 1835-06-01.
(c) Use the earliest day only.
Recommended: (a) overlap, because the tool is meant for research planning where "possibly in range" is the useful answer, and because open bounds then behave naturally (`before 1790` overlaps "to 1800"). Missing date and unknown bounds: not a match when any bound is set. Bound inputs given as a year: from = 1 January and to = 31 December of that year. Julian dates: compare through the existing bounds, not converted in storage.
Question: Confirm (a) or choose another option, and confirm that unknown and missing dates never match a date bound. Consequence: events dated `before 1790` match a filter "to 1800", and the old year filter semantics differ (OQ-3).

### OQ-3: Existing filters not in the starter, and date input format

**Status: Resolved** for the filters. The event type checkboxes and the birth, death and marriage year ranges are replaced by Event_Conditions. An Event_Condition with a chosen event type (Födelse, Död, Vigsel or any other event type) supports a date range, so date filtering is generic for all event types. The DNA tab is renamed "DNA och Kluster" (English descriptive name "DNA and Clusters"), and the existing cluster name filter with its autocomplete moves into it with unchanged behavior. New advanced DNA and cluster filters stay out of scope. The date input granularity (year, year-month or full ISO date, with errors blocking Apply and OK) is an **Accepted default, may be revisited**.

The current dialog has filters that no tab in the starter holds: event type checkboxes (at least one of the checked types, including family events through `Family.event_ids`), birth, death and marriage year ranges (year of the first birth, death or marriage event, `exact` and `about` dates only), and the DNA cluster name (case-insensitive substring over cluster names). The starter says to preserve existing functionality and also excludes cluster filtering as an advanced DNA filter.
Options for each: (a) keep as is in a suitable tab, (b) replace by an Event_Condition equivalent (for example "birth between years" through Has birth with a date range) with the known semantic differences (first event against any event, date representations of OQ-2, OR across types against AND), (c) remove with approval.
Recommended: event type checkboxes and the three year ranges are replaced by Event_Conditions (b), with the differences listed in the design and the old tests updated by decision. The cluster filter is kept (a) as a field in the DNA tab, since removing it loses function and the starter excludes only new advanced filters.
Related: filter date input granularity. Recommended: year, year-month or full ISO date (the form of `DateValue.value`), with the bounds rule of OQ-2. A from date after the to date, or unreadable input, is shown as an error and blocks Apply and OK (Requirement 12.11 and 12.12). The alternative is to accept the input and give an empty result.

### OQ-4: Parish filter behaviors to preserve and the `socken` migration

**Status: Resolved.** The Place_Filter accepts every kind of place (any type, any level) and uses the Place_Selector, the same existing place combo selection widget used when adding or editing the place of an event. The user picks an existing place, with no free-text or partial-name matching. Matching is by place id, including Descendant_Places. The old parish name-equality behavior is not preserved. The Event_Condition place setting uses the same selector, extended with Has place and Missing place. Residences and `from_place` do not count for the Place_Filter (accepted default).

Current behavior: typed text, case-insensitive equality with the name of a place of type `parish` (not substring). Matches persons with an event whose place is that parish or a `church` or `cemetery` directly under a parish of that name. Same-named parishes match together because the match is by name. Only events that list the person as participant count; family events through `Family.event_ids`, residences (`ResidenceFact`) and `from_place` do not count. The place editor migrates `parish` to `socken` for Swedish places, so the current filter does not recognise migrated parishes, and a `church` below a `socken` is also not found.
Question: Which behaviors must survive in the Place_Filter?
Recommended: preserve (1) inclusion of all places below the selected place at any depth (superset of the church and cemetery rule), (2) inclusion of the selected place itself. Do not preserve name equality across places (replaced by id as the starter requires), the dependency on the place type `parish`, or the participant-only scope. Open: whether residences, `from_place` and family events count for the Place_Filter. Recommended: event places (including family events of the person) count, residences and `from_place` do not, matching the Event place definition in Requirement 13.
Also open: whether a project with a place typed `parish` and one with the same name typed `socken` must be selectable the same way. Recommended: yes, any place of any type is selectable.

### OQ-5: Starter text calls Title and Occupation "new"

**Status: Accepted default, may be revisited.**

They exist already. Recommended: treat them as preserved and move them to the General tab; only Notes, Birth surname and gender are new. Confirm.

### OQ-6: Hidden persons

**Status: Accepted default, may be revisited.**

`build_person_display_list` skips persons without names, so they never appear in the list. Recommended: unchanged, and the filter works on the same set.

### OQ-7: Name filters, birth surname

**Status: Accepted default, may be revisited.**

Current surname filter matches any Name record regardless of type. `Name.type` has the values `birth`, `married`, `adopted` and `other`. The starter proposes "Birth surname".
Recommended: Surname keeps matching any Name record; Birth surname matches Name records of type `birth` only. If the person has no Name of type `birth`, the person does not match. Confirm. Also confirm that Given names and Surname keep matching on different Name records (current behavior).

### OQ-8: Which events belong to a person

**Status: Accepted default, may be revisited.**

Current helpers count events that list the person as participant (any role, for example a witness) and events in `event_ids` of families where the person is a partner. A witness at a marriage therefore "has a marriage".
Options: (a) any participant role plus family events (current), (b) only roles that denote the person as subject (for example principal, partner) plus family events.
Recommended: (a) for consistency with the current event type filter and the person list, with the role shown as an open design option. Confirm. Also confirm that events deduplicate by event id (Requirement 11.11), and that two different `custom_type_name` values of `custom_individual_event` are the same event type (recommended: same type, since the type key is the same).

### OQ-9: What counts as "an associated source" of an event

**Status: Resolved.** Any of the four citation locations (event, date, place, from-place) counts as an associated source. An event with only a place citation counts as having a source.

`event_citations.py` returns citations on the event, on the date, on the place and on the from-place. The starter says "the existing event-source association model".
Options: (a) any of the four locations, (b) event-level only, (c) event-level plus date and place.
Recommended: (a) any of the four, through `cited_source_ids`/`event_citations`, because the existing source statistics also read all four. Confirm. Also confirm that an event with a place citation but no event-level citation counts as having a source.

### OQ-10: Event place and "Has place"

**Status: Accepted default, may be revisited.**

An event may have `place` and, for `flytt`, `from_place`. Recommended: only `place` (the destination for `flytt`) counts for Has place, Missing place, Specific place and the Place_Filter. Confirm. A dangling place id: recommended Requirement 13.9.

### OQ-11: Event type list

**Status: Accepted default, may be revisited.**

`filter_dialog.py` has its own copy of the types that lacks `flytt`; `swedish_locale.py` has the full set. Events may also carry types that are in neither list (imported data). Recommended: build the list from `EVENT_TYPE_LABELS` and add types present in the project data that have no label, labelled with their key. Confirm.

### OQ-12: Biological parents, definition and missing links

**Status: Resolved.** Biological parents are determined only from `ParentChildLink` records with `parentage_type` `biological` (explicit links only, as in the graph builder). A family child without an explicit link does not count as biologically linked. Distinct persons are counted, and links with `parent_id` None are ignored. Option (a) of the recommendation is therefore replaced by the graph builder rule.

A parent of a child comes from `Family.partners` of a family that lists the child in `children`, with the type from `ParentChildLink`. The person detail panel treats a child without link as biological; `relationship/graph_builder.py` creates edges only from explicit links. A family can have more than two partners, and a link can have `parent_id = None`. A person can be a child in several families.
Recommended: (a) a parent is a distinct person reached through an explicit `ParentChildLink` of type `biological`, and a family child without any link to a partner counts as biologically linked to the partners of the family (matching the detail panel and `LineageComputer`); (b) distinct persons are counted, so the result is Has both only when two distinct persons exist; (c) a link with `parent_id = None` is no parent; (d) more than two biological parents count as Has both. Confirm or choose the graph builder rule.

### OQ-13: Children, partners and siblings definition

**Status: Accepted default, may be revisited.**

Recommended: Children = persons linked as child to the person through any parentage type (a foster or adoptive child is a child); Partners = other partners in a `Family` where the person is a partner, regardless of children and of event data; Siblings = persons who share at least one parent of any type with the person, with full and half siblings both counted, excluding the person. The starter says "half-siblings included" and "reuse existing relationship model". Confirm whether Children and Siblings must be restricted to biological links (as the Biological Parents setting is).

**Resolved decision:** The Siblings option is split into "Har biologiska" (key `has_biological`: a shared parent through biological `ParentChildLink` records on both sides) and "Har biologiska, adoptiv och/eller foster" (key `has`: a shared parent of any parentage type, the previous Has meaning), besides All and Missing (unchanged). Children stays at any parentage type.

### OQ-14: Other parentage types in traversal

**Status: Accepted default, may be revisited.**

Types `step`, `legal` and `unknown_donor` exist. Recommended: never followed by the Ancestor_Filter and the Descendant_Filter. The existing `LineageComputer` (used for the main person dots) follows all families regardless of type and excludes the starting person; the filter needs type-aware traversal and inclusion of the start. Question: extend `LineageComputer` with options (the main person dots keep the current behavior by default) or write a separate traversal? Recommended: extend with options, keeping the default behavior. The filter's link type for a child without link follows OQ-12.

### OQ-15: Starting person

**Status: Accepted default, may be revisited.**

The starting person of the Ancestor_Filter and Descendant_Filter is included only if the person satisfies all other settings (Requirement 17.11); the same for the DNA_Match_Filter. Confirm that "include" means "is a candidate before the other filters", not "always shown".

### OQ-16: Existing person-id filters

**Status: Resolved.** Decision (confirmed by the user): option (b) extended. Both context actions replace the whole Applied_State with a neutral Filter_Model and apply it. "Filtrera på DNA-träffar" sets the DNA_Match_Filter to the right-clicked person and selects that person; a person without DNA profile gives the message "Personen har inga DNA-profiler registrerade." and changes nothing (Requirement 18.17 to 18.20). "Filtrera källans personer" sets the new Source_Filter (Requirement 26). The separate person-id filter (`apply_person_id_filter`, `apply_dna_match_filter`) is removed or no longer used by these actions. The filter indicator and the "Visa alla" behavior are those of every filter (Requirement 20.10, 20.15).

Original question: "Filtrera på DNA-träffar" (context menu) and "Filtrera källans personer" replace the filtered list with a fixed set of person ids, and the next list refresh re-evaluates the stored criteria and loses that set. They are not part of the starter.
Options: (a) keep them as they are; (b) turn the DNA match menu action into a setting of the new DNA_Match_Filter and show it in the Sidebar; (c) keep both, with the person-id filters combined by AND with the Applied_State.
Recommended: (a) now, with the existing behavior, because the starter forbids changes beyond its scope; note that the DNA context action overlaps the new DNA_Match_Filter. Confirm, and say whether the filter indicator of the main window (Requirement 20.2) must also show for these.

### OQ-17: Dialog modality, lifetime and stale references

**Status: Accepted default, may be revisited.**

`FilterDialog` is non-modal and reused. With Cancel and an Edited_State, the dialog can stay open while the user edits persons, places or DNA data in the main window. A selected person or place can be deleted, and the available persons for the DNA selector can change.
Question: Keep non-modal? Recommended: keep non-modal, refresh the selector lists when the dialog is shown, and show a selected entity that no longer exists as "(saknad person)" or "(okänd plats)" (compare `_select_place` in the event editor), which still counts as an Active_Condition that matches nobody and can be removed. Confirm.

### OQ-18: Geometry key and splitter storage

**Status: Accepted default, may be revisited.**

The Geometry_Keeper keys by class name, so a new class named `FilterDialog` restores the old 780×560 geometry. Splitter state has a precedent in `AppSettings.comparison_window_state` (a dict keyed by window type, validated on load). Recommended: reuse `comparison_window_state` under the geometry key, or add a field next to `window_geometries`, validated like `_deserialize_window_geometries`; keep the key `FilterDialog` (the old geometry is a valid size). Choose: reuse the existing dict or add a field. Note that this is a settings file change, not a project format change.

### OQ-19: Swedish labels and the "filter active" indicator

**Status: Accepted default, may be revisited.** The tab label "DNA och Kluster" is decided in OQ-3.

No labels exist for the new elements. The design will contain a label table. Recommended terms: "Aktiva filter (N)", "Rensa alla filter", "Allmänt", "Händelser och platser", "Släktskap", "DNA", "Forskningsärenden", "Biologiska föräldrar". Confirm or supply the terms. Indicator in the main window: recommended that the filter button text becomes bold or gets a marker while the Applied_State is active, and the toggle button keeps its text ("Visa filtrerade" / "Visa alla"). The starter example "Antal personer 3212 (47)" lacks the colon that the code shows ("Antal personer: 3212 (47)"); recommended: the counter stays as in the code.

### OQ-20: Reuse of the place selector, the date input and the person selector

**Status: Partly resolved.** The place selector decision is made in OQ-4: the filter reuses the existing place combo selection widget (Place_Selector). The date input and person selector choices are an **Accepted default, may be revisited**.

No shared place selector exists; three places build a `QComboBox` with `QCompleter` themselves. The date input is built inline in the event editor with `DateFormState` and a qualifier combo, which allows qualifiers a filter bound does not need. Person selectors: `PersonSearchWidget` (line edit with completer, clear button) and `SearchComboBox` (editable combo with substring search, Swedish sort).
Options: (a) extract a shared place selector class from the event editor with an optional extra entry list, and use it in the event editor, the residence editor and the filter; (b) build a filter-specific place selector on `SearchComboBox` and leave the editors unchanged.
Recommended: (b) at first, because the starter requires that the selector's behavior elsewhere is not negatively affected, and because (a) touches three editors. For dates, reuse `date_semantics` and the ISO text format with a plain line edit in the filter, instead of the qualifier UI of the event editor. For persons, reuse `SearchComboBox` with `sort_by_display_text` (Swedish order), as the `person-picker-search-sort` spec did for other pickers. Confirm.

### OQ-21: Gender values

**Status: Accepted default, may be revisited.**

`_VALID_SEX` is `M`, `F`, `X`, `U`. The display code also mentions an empty value. Recommended mapping: Male=`M`, Female=`F`, Other=`X`, Unknown=`U` plus any other value including empty. Confirm.

### OQ-22: Removal of research case conditions in the Sidebar

**Status: Accepted default, may be revisited.**

Resetting "Saknar forskningsärenden" re-enables Status and Actions, which then are neutral. Resetting Cases to "Har forskningsärenden" while Status is set would make Status the only active research condition. Recommended: each selector is its own entry and the remove button resets only that selector, except that removing Cases resets nothing else. Confirm.

### OQ-23: Performance targets

**Status: Accepted default, may be revisited.**

The comment in `build_person_display_list` records 3,500 persons and 16,600 events as an earlier measured case. The starter gives no time limit. Recommended: the design sets a limit after a measurement with the current code, and indexes are added only after a measurement shows a benefit. Confirm the sizes in Requirement 22.8 or give others.

### OQ-24: Applying an all-neutral filter

**Status: Accepted default, may be revisited.**

Pressing OK or Apply with all settings neutral switches the panel to the filtered view and shows all persons, with the counter "total (total)". Recommended: unchanged, as today. Confirm.

### OQ-25: Minimum dialog size and event condition limit

**Status: Resolved.** Both limits are accepted: 20 Event_Conditions and a minimum dialog size of 640 by 480 pixels.
Requirement 3.2 sets a minimum dialog size of 640 by 480 pixels, and the Glossary sets Maximum_Event_Conditions to 20 (Requirements 1.6, 1.7 and 10.1). Are both values acceptable? Recommended default: yes. Confirm or give other values.

### OQ-26: Cause of death evaluated on the same death event

**Status: Resolved.** Cause of death is evaluated on the same death event as the rest of the Event_Condition.
Requirement 15 criteria 5, 6 and 9 evaluate the cause of death requirement on the same death event that satisfies the other requirements of the Event_Condition, in line with Requirement 11.2. Missing cause of death then matches a person who has at least one death event without cause, even if another death event of the person has a cause. Recommended default: same-event evaluation, as written. Confirm.

### OQ-27: Asterisk (call name marker) in name filters

**Status: Resolved.** In stored given names the asterisk `*` marks the call name (tilltalsnamn). All name filtering matches partially (case-insensitive substring) and the asterisk is never part of the search text: the filter removes `*` from the Given names search text and from the stored given names before matching. A Given names search text consisting only of `*` (or whitespace and `*`) is treated as empty (no restriction, not an Active_Condition), and `Torbjörn*` behaves like `Torbjörn`. Surname, Birth surname, Title, Occupation and Notes match partially in the same way (Requirement 7 criterion 14, Requirement 8 criterion 2).
Intended difference from the old filter: the old filter treated `*` in the search text literally, so such a search matched nothing. This is the only change to the matching behavior of the preserved name filters (Requirement 21 criteria 2 and 8).

### OQ-28: Filter reset when a project is opened, created or closed

**Status: Resolved.** The applied filter is reset to the Neutral_State whenever a project is opened or created (including when it is loaded over an open project) or closed. Ordinary refreshes after edits keep the filter (Requirement 20 criteria 13 and 14). This supersedes any earlier assumption that the filter is not reset when a new project is loaded over an open one.
