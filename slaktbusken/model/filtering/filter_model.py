"""Qt-free filter model for the person list filter dialog.

``FilterModel`` bundles one settings dataclass per tab. Every settings class
reports its own Active_Conditions and can reset itself, so adding a setting
touches only its own tab's class. Counts are always derived from
``active_conditions()``; nothing is cached.

Neutral_State sentinels: ``""`` for text fields, ``"all"`` for option
settings and ``None`` for place/person selections.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Optional

from slaktbusken.model.filtering.event_condition import (
    MAXIMUM_EVENT_CONDITIONS,
    EventCondition,
)
from slaktbusken.ui.swedish_locale import (
    FILTER_BIOLOGICAL_PARENTS_LABELS,
    FILTER_DNA_PROFILE_LABELS,
    FILTER_FIELD_BIOLOGICAL_PARENTS,
    FILTER_FIELD_BIRTH_SURNAME,
    FILTER_FIELD_CHILDREN,
    FILTER_FIELD_CLUSTER,
    FILTER_FIELD_DNA_MATCH,
    FILTER_FIELD_DNA_PROFILE,
    FILTER_FIELD_GENDER,
    FILTER_FIELD_GIVEN,
    FILTER_FIELD_NOTES,
    FILTER_FIELD_OCCUPATION,
    FILTER_FIELD_PARTNERS,
    FILTER_FIELD_PLACE,
    FILTER_FIELD_SIBLINGS,
    FILTER_FIELD_SOURCE,
    FILTER_FIELD_SURNAME,
    FILTER_FIELD_TITLE,
    FILTER_HAS_MISSING_LABELS,
    FILTER_SIBLINGS_LABELS,
    FILTER_ANCESTOR_SECTION,
    FILTER_DESCENDANT_SECTION,
    SEX_LABELS,
)

# Tab identifiers, used in ActiveCondition.tab and FilterModel.tab_count().
TAB_GENERAL = "general"
TAB_EVENTS_PLACES = "events_places"
TAB_RELATIONSHIPS = "relationships"
TAB_DNA_CLUSTERS = "dna_clusters"
TAB_RESEARCH = "research"
TABS: tuple[str, ...] = (
    TAB_GENERAL,
    TAB_EVENTS_PLACES,
    TAB_RELATIONSHIPS,
    TAB_DNA_CLUSTERS,
    TAB_RESEARCH,
)

MAX_DESCRIPTION_LENGTH = 100

# Neutral_State values.
NEUTRAL_OPTION = "all"
NEUTRAL_TEXT = ""

# Research selector options (same keys and labels as the previous filter dialog).
RESEARCH_CASES_LABELS: dict[str, str] = {
    "all": "Alla personer",
    "has": "Har forskningsärenden",
    "none": "Saknar forskningsärenden",
}
RESEARCH_STATUS_FILTER_LABELS: dict[str, str] = {
    "all": "Alla statusar",
    "open": "Minst ett ej avslutat ärende",
    "closed_only": "Enbart avslutade ärenden",
}
RESEARCH_ACTIONS_LABELS: dict[str, str] = {
    "all": "Alla åtgärder",
    "pending": "Minst en ej genomförd åtgärd",
    "completed": "Minst en genomförd åtgärd",
    "none": "Inga forskningsåtgärder",
}
_FIELD_RESEARCH_CASES = "Ärenden"
_FIELD_RESEARCH_STATUS = "Status"
_FIELD_RESEARCH_ACTIONS = "Åtgärder"

# Gender setting: "all" (neutral) or the person's ``sex`` value.
GENDER_ALL = "all"


@dataclass(frozen=True)
class ActiveCondition:
    """One entry the Sidebar lists.

    ``reset`` is a closure over the owning settings object; calling it
    restores only the setting(s) of this condition to their Neutral_State.
    """

    key: str
    tab: str
    description: str
    reset: Callable[[], None]
    focus_hint: str
    tooltip: str = ""


def truncate_description(text: str) -> str:
    """Limit ``text`` to ``MAX_DESCRIPTION_LENGTH`` characters."""
    if len(text) <= MAX_DESCRIPTION_LENGTH:
        return text
    return text[: MAX_DESCRIPTION_LENGTH - 1] + "…"


def make_condition(
    key: str,
    tab: str,
    description: str,
    reset: Callable[[], None],
    focus_hint: Optional[str] = None,
) -> ActiveCondition:
    """Build an ActiveCondition with a truncated description."""
    return ActiveCondition(
        key=key,
        tab=tab,
        description=truncate_description(description),
        reset=reset,
        focus_hint=key if focus_hint is None else focus_hint,
    )


def _text_active(value: str) -> bool:
    return value.strip() != NEUTRAL_TEXT


def _reset_attrs(owner: object, **neutral: object) -> Callable[[], None]:
    """Closure that sets the given attributes of ``owner`` to neutral values."""

    def reset() -> None:
        for name, value in neutral.items():
            setattr(owner, name, value)

    return reset


def _text_condition(
    owner: object,
    attr: str,
    key: str,
    tab: str,
    label: str,
) -> Optional[ActiveCondition]:
    value = getattr(owner, attr)
    if not _text_active(value):
        return None
    return make_condition(
        key, tab, f"{label}: {value.strip()}", _reset_attrs(owner, **{attr: NEUTRAL_TEXT})
    )


def _option_condition(
    owner: object,
    attr: str,
    key: str,
    tab: str,
    label: str,
    option_labels: dict[str, str],
) -> Optional[ActiveCondition]:
    value = getattr(owner, attr)
    if value == NEUTRAL_OPTION:
        return None
    text = option_labels.get(value, value)
    return make_condition(
        key, tab, f"{label}: {text}", _reset_attrs(owner, **{attr: NEUTRAL_OPTION})
    )


def _compact(items: list[Optional[ActiveCondition]]) -> list[ActiveCondition]:
    return [item for item in items if item is not None]


@dataclass
class GeneralSettings:
    """Settings of the General tab."""

    given: str = NEUTRAL_TEXT
    surname: str = NEUTRAL_TEXT
    birth_surname: str = NEUTRAL_TEXT
    gender: str = GENDER_ALL
    title: str = NEUTRAL_TEXT
    occupation: str = NEUTRAL_TEXT
    notes: str = NEUTRAL_TEXT

    def active_conditions(self) -> list[ActiveCondition]:
        tab = TAB_GENERAL
        return _compact(
            [
                _text_condition(self, "given", "general.given", tab, FILTER_FIELD_GIVEN),
                _text_condition(self, "surname", "general.surname", tab, FILTER_FIELD_SURNAME),
                _text_condition(
                    self,
                    "birth_surname",
                    "general.birth_surname",
                    tab,
                    FILTER_FIELD_BIRTH_SURNAME,
                ),
                _option_condition(
                    self, "gender", "general.gender", tab, FILTER_FIELD_GENDER, SEX_LABELS
                ),
                _text_condition(self, "title", "general.title", tab, FILTER_FIELD_TITLE),
                _text_condition(
                    self, "occupation", "general.occupation", tab, FILTER_FIELD_OCCUPATION
                ),
                _text_condition(self, "notes", "general.notes", tab, FILTER_FIELD_NOTES),
            ]
        )

    def reset(self) -> None:
        self.given = NEUTRAL_TEXT
        self.surname = NEUTRAL_TEXT
        self.birth_surname = NEUTRAL_TEXT
        self.gender = GENDER_ALL
        self.title = NEUTRAL_TEXT
        self.occupation = NEUTRAL_TEXT
        self.notes = NEUTRAL_TEXT


@dataclass
class EventsPlacesSettings:
    """Settings of the Events and Places tab (Place_Filter and Event_Conditions)."""

    place_id: Optional[str] = None
    source_id: Optional[str] = None
    conditions: list[EventCondition] = field(default_factory=list)

    def add_condition(self) -> bool:
        """Append a neutral Has condition; ``False`` when the list is full."""
        if len(self.conditions) >= MAXIMUM_EVENT_CONDITIONS:
            return False
        self.conditions.append(EventCondition())
        return True

    def remove_condition(self, index: int) -> None:
        """Remove the condition at ``index``; other conditions are unchanged."""
        del self.conditions[index]

    def _remove_by_identity(self, condition: EventCondition) -> Callable[[], None]:
        def reset() -> None:
            for position, existing in enumerate(self.conditions):
                if existing is condition:
                    del self.conditions[position]
                    return

        return reset

    def active_conditions(self) -> list[ActiveCondition]:
        conditions: list[ActiveCondition] = []
        if self.place_id is not None:
            conditions.append(
                make_condition(
                    "events_places.place",
                    TAB_EVENTS_PLACES,
                    f"{FILTER_FIELD_PLACE}: {self.place_id}",
                    _reset_attrs(self, place_id=None),
                )
            )
        if self.source_id is not None:
            conditions.append(
                make_condition(
                    "events_places.source",
                    TAB_EVENTS_PLACES,
                    f"{FILTER_FIELD_SOURCE}: {self.source_id}",
                    _reset_attrs(self, source_id=None),
                )
            )
        for index, condition in enumerate(self.conditions):
            conditions.append(
                make_condition(
                    f"events_places.condition.{index}",
                    TAB_EVENTS_PLACES,
                    condition.description(),
                    self._remove_by_identity(condition),
                )
            )
        return conditions

    def reset(self) -> None:
        self.place_id = None
        self.source_id = None
        self.conditions.clear()


@dataclass
class PersonRelationFilter:
    """Ancestor_Filter or Descendant_Filter: a person and two type checkboxes."""

    person_id: Optional[str] = None
    include_adoptive: bool = False
    include_foster: bool = False

    def is_active(self) -> bool:
        return self.person_id is not None

    def reset(self) -> None:
        self.person_id = None
        self.include_adoptive = False
        self.include_foster = False


@dataclass
class RelationshipSettings:
    """Settings of the Relationships tab."""

    biological_parents: str = NEUTRAL_OPTION
    children: str = NEUTRAL_OPTION
    partners: str = NEUTRAL_OPTION
    siblings: str = NEUTRAL_OPTION
    ancestor_filter: PersonRelationFilter = field(default_factory=PersonRelationFilter)
    descendant_filter: PersonRelationFilter = field(default_factory=PersonRelationFilter)

    def active_conditions(self) -> list[ActiveCondition]:
        tab = TAB_RELATIONSHIPS
        result = _compact(
            [
                _option_condition(
                    self,
                    "biological_parents",
                    "relationships.biological_parents",
                    tab,
                    FILTER_FIELD_BIOLOGICAL_PARENTS,
                    FILTER_BIOLOGICAL_PARENTS_LABELS,
                ),
                _option_condition(
                    self,
                    "children",
                    "relationships.children",
                    tab,
                    FILTER_FIELD_CHILDREN,
                    FILTER_HAS_MISSING_LABELS,
                ),
                _option_condition(
                    self,
                    "partners",
                    "relationships.partners",
                    tab,
                    FILTER_FIELD_PARTNERS,
                    FILTER_HAS_MISSING_LABELS,
                ),
                _option_condition(
                    self,
                    "siblings",
                    "relationships.siblings",
                    tab,
                    FILTER_FIELD_SIBLINGS,
                    FILTER_SIBLINGS_LABELS,
                ),
            ]
        )
        for key, label, relation in (
            ("relationships.ancestor", FILTER_ANCESTOR_SECTION, self.ancestor_filter),
            ("relationships.descendant", FILTER_DESCENDANT_SECTION, self.descendant_filter),
        ):
            if relation.is_active():
                result.append(
                    make_condition(
                        key, tab, f"{label}: {relation.person_id}", relation.reset
                    )
                )
        return result

    def reset(self) -> None:
        self.biological_parents = NEUTRAL_OPTION
        self.children = NEUTRAL_OPTION
        self.partners = NEUTRAL_OPTION
        self.siblings = NEUTRAL_OPTION
        self.ancestor_filter.reset()
        self.descendant_filter.reset()


@dataclass
class DnaClusterSettings:
    """Settings of the DNA and Clusters tab."""

    profile_existence: str = NEUTRAL_OPTION
    dna_match_person_id: Optional[str] = None
    cluster_name: str = NEUTRAL_TEXT

    def active_conditions(self) -> list[ActiveCondition]:
        tab = TAB_DNA_CLUSTERS
        result = _compact(
            [
                _option_condition(
                    self,
                    "profile_existence",
                    "dna_clusters.profile",
                    tab,
                    FILTER_FIELD_DNA_PROFILE,
                    FILTER_DNA_PROFILE_LABELS,
                )
            ]
        )
        if self.dna_match_person_id is not None:
            result.append(
                make_condition(
                    "dna_clusters.match",
                    tab,
                    f"{FILTER_FIELD_DNA_MATCH}: {self.dna_match_person_id}",
                    _reset_attrs(self, dna_match_person_id=None),
                )
            )
        cluster = _text_condition(
            self, "cluster_name", "dna_clusters.cluster", tab, FILTER_FIELD_CLUSTER
        )
        if cluster is not None:
            result.append(cluster)
        return result

    def reset(self) -> None:
        self.profile_existence = NEUTRAL_OPTION
        self.dna_match_person_id = None
        self.cluster_name = NEUTRAL_TEXT


@dataclass
class ResearchSettings:
    """Settings of the Research Cases tab (Cases, Status, Actions)."""

    cases: str = NEUTRAL_OPTION
    status: str = NEUTRAL_OPTION
    actions: str = NEUTRAL_OPTION

    def active_conditions(self) -> list[ActiveCondition]:
        tab = TAB_RESEARCH
        return _compact(
            [
                _option_condition(
                    self, "cases", "research.cases", tab, _FIELD_RESEARCH_CASES,
                    RESEARCH_CASES_LABELS,
                ),
                _option_condition(
                    self, "status", "research.status", tab, _FIELD_RESEARCH_STATUS,
                    RESEARCH_STATUS_FILTER_LABELS,
                ),
                _option_condition(
                    self, "actions", "research.actions", tab, _FIELD_RESEARCH_ACTIONS,
                    RESEARCH_ACTIONS_LABELS,
                ),
            ]
        )

    def reset(self) -> None:
        self.cases = NEUTRAL_OPTION
        self.status = NEUTRAL_OPTION
        self.actions = NEUTRAL_OPTION


@dataclass
class FilterModel:
    """All filter settings of the person list filter dialog."""

    general: GeneralSettings = field(default_factory=GeneralSettings)
    events_places: EventsPlacesSettings = field(default_factory=EventsPlacesSettings)
    relationships: RelationshipSettings = field(default_factory=RelationshipSettings)
    dna_clusters: DnaClusterSettings = field(default_factory=DnaClusterSettings)
    research: ResearchSettings = field(default_factory=ResearchSettings)

    def _tab_settings(self) -> tuple[object, ...]:
        # Order matches TABS.
        return (
            self.general,
            self.events_places,
            self.relationships,
            self.dna_clusters,
            self.research,
        )

    def active_conditions(self) -> list[ActiveCondition]:
        """All Active_Conditions, in tab order. Recomputed on every call."""
        result: list[ActiveCondition] = []
        for settings in self._tab_settings():
            result.extend(settings.active_conditions())  # type: ignore[attr-defined]
        return result

    def tab_count(self, tab: str) -> int:
        """Number of Active_Conditions belonging to ``tab``."""
        return sum(1 for c in self.active_conditions() if c.tab == tab)

    def total_count(self) -> int:
        """Number of Active_Conditions over all tabs."""
        return len(self.active_conditions())

    def reset_all(self) -> None:
        """Return every setting to its Neutral_State."""
        for settings in self._tab_settings():
            settings.reset()  # type: ignore[attr-defined]

    def clone(self) -> FilterModel:
        """Deep copy, used for the Edited/Applied split."""
        return copy.deepcopy(self)
