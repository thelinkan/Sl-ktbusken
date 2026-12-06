"""Shared Hypothesis strategies for the filter model property tests.

Option keys are taken from the real label dictionaries so the strategies
follow the model and the Swedish locale.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from hypothesis import strategies as st

from slaktbusken.model.filtering.event_condition import (
    CONDITION_HAS,
    CONDITION_MISSING,
    CONDITION_MULTIPLE,
    EVENT_TYPE_ALL,
    MAXIMUM_EVENT_CONDITIONS,
    EventCondition,
)
from slaktbusken.model.filtering.filter_model import (
    RESEARCH_ACTIONS_LABELS,
    RESEARCH_CASES_LABELS,
    RESEARCH_STATUS_FILTER_LABELS,
    DnaClusterSettings,
    EventsPlacesSettings,
    FilterModel,
    GeneralSettings,
    PersonRelationFilter,
    RelationshipSettings,
    ResearchSettings,
)
from slaktbusken.ui.swedish_locale import (
    EVENT_TYPE_LABELS,
    FILTER_BIOLOGICAL_PARENTS_LABELS,
    FILTER_CAUSE_OF_DEATH_OPTION_LABELS,
    FILTER_DNA_PROFILE_LABELS,
    FILTER_HAS_MISSING_LABELS,
    FILTER_PLACE_OPTION_LABELS,
    FILTER_SIBLINGS_LABELS,
    FILTER_SOURCE_OPTION_LABELS,
)

GENDER_KEYS = ["all", "M", "F", "X", "U"]
CONDITION_TYPES = [CONDITION_HAS, CONDITION_MISSING, CONDITION_MULTIPLE]
PLACE_OPTIONS = ["empty", "has", "missing", "specific"]
SOURCE_OPTIONS = ["all", "has", "missing"]
CAUSE_OF_DEATH_OPTIONS = ["all", "has", "missing", "specific"]
EVENT_TYPES = [EVENT_TYPE_ALL, *EVENT_TYPE_LABELS.keys()]

# Text values: empty, whitespace-only (neutral) or non-empty (active).
_text = st.one_of(
    st.just(""),
    st.just("  "),
    st.text(alphabet="abcåäöABCÅÄÖ -", min_size=1, max_size=12),
)
_active_text = st.text(alphabet="abcåäöABC", min_size=1, max_size=12)
_id = st.from_regex(r"I[0-9]{1,4}", fullmatch=True)
_optional_id = st.one_of(st.none(), _id)
_source_id = st.from_regex(r"S[0-9]{1,4}", fullmatch=True)
_optional_source_id = st.one_of(st.none(), _source_id)
_date = st.one_of(st.none(), st.from_regex(r"1[5-9][0-9]{2}(-[01][0-9]-[0-3][0-9])?", fullmatch=True))


def _keys(labels: dict[str, str]) -> list[str]:
    return list(labels.keys())


@st.composite
def general_settings(draw: st.DrawFn) -> GeneralSettings:
    return GeneralSettings(
        given=draw(_text),
        surname=draw(_text),
        birth_surname=draw(_text),
        gender=draw(st.sampled_from(GENDER_KEYS)),
        title=draw(_text),
        occupation=draw(_text),
        notes=draw(_text),
    )


@st.composite
def person_relation_filters(draw: st.DrawFn) -> PersonRelationFilter:
    return PersonRelationFilter(
        person_id=draw(_optional_id),
        include_adoptive=draw(st.booleans()),
        include_foster=draw(st.booleans()),
    )


@st.composite
def relationship_settings(draw: st.DrawFn) -> RelationshipSettings:
    return RelationshipSettings(
        biological_parents=draw(st.sampled_from(_keys(FILTER_BIOLOGICAL_PARENTS_LABELS))),
        children=draw(st.sampled_from(_keys(FILTER_HAS_MISSING_LABELS))),
        partners=draw(st.sampled_from(_keys(FILTER_HAS_MISSING_LABELS))),
        siblings=draw(st.sampled_from(_keys(FILTER_SIBLINGS_LABELS))),
        ancestor_filter=draw(person_relation_filters()),
        descendant_filter=draw(person_relation_filters()),
    )


@st.composite
def dna_cluster_settings(draw: st.DrawFn) -> DnaClusterSettings:
    return DnaClusterSettings(
        profile_existence=draw(st.sampled_from(_keys(FILTER_DNA_PROFILE_LABELS))),
        dna_match_person_id=draw(_optional_id),
        cluster_name=draw(_text),
    )


@st.composite
def research_settings(draw: st.DrawFn) -> ResearchSettings:
    return ResearchSettings(
        cases=draw(st.sampled_from(_keys(RESEARCH_CASES_LABELS))),
        status=draw(st.sampled_from(_keys(RESEARCH_STATUS_FILTER_LABELS))),
        actions=draw(st.sampled_from(_keys(RESEARCH_ACTIONS_LABELS))),
    )


@st.composite
def event_conditions(draw: st.DrawFn) -> EventCondition:
    place_option = draw(st.sampled_from(PLACE_OPTIONS))
    cause_option = draw(st.sampled_from(CAUSE_OF_DEATH_OPTIONS))
    return EventCondition(
        condition_type=draw(st.sampled_from(CONDITION_TYPES)),
        event_type=draw(st.sampled_from(EVENT_TYPES)),
        date_from=draw(_date),
        date_to=draw(_date),
        place_option=place_option,
        place_id=draw(_id) if place_option == "specific" else None,
        source_option=draw(st.sampled_from(SOURCE_OPTIONS)),
        cause_of_death_option=cause_option,
        cause_of_death_text=draw(_text) if cause_option == "specific" else "",
    )


@st.composite
def event_condition_lists(draw: st.DrawFn) -> list[EventCondition]:
    """0..20 conditions; the at-capacity length of 20 is drawn explicitly often."""
    size = draw(
        st.one_of(
            st.integers(0, MAXIMUM_EVENT_CONDITIONS),
            st.just(MAXIMUM_EVENT_CONDITIONS),
        )
    )
    return [draw(event_conditions()) for _ in range(size)]


@st.composite
def events_places_settings(draw: st.DrawFn) -> EventsPlacesSettings:
    return EventsPlacesSettings(
        place_id=draw(_optional_id),
        source_id=draw(_optional_source_id),
        conditions=draw(event_condition_lists()),
    )


@st.composite
def filter_models(draw: st.DrawFn) -> FilterModel:
    return FilterModel(
        general=draw(general_settings()),
        events_places=draw(events_places_settings()),
        relationships=draw(relationship_settings()),
        dna_clusters=draw(dna_cluster_settings()),
        research=draw(research_settings()),
    )


# --- Mutations -------------------------------------------------------------

# (tab attribute, field attribute, neutral value, strategy of active values)
_FIELD_TARGETS: list[tuple[str, str, Any, st.SearchStrategy[Any]]] = [
    ("general", "given", "", _active_text),
    ("general", "surname", "", _active_text),
    ("general", "birth_surname", "", _active_text),
    ("general", "gender", "all", st.sampled_from(GENDER_KEYS[1:])),
    ("general", "title", "", _active_text),
    ("general", "occupation", "", _active_text),
    ("general", "notes", "", _active_text),
    ("events_places", "place_id", None, _id),
    ("events_places", "source_id", None, _source_id),
    (
        "relationships",
        "biological_parents",
        "all",
        st.sampled_from([k for k in FILTER_BIOLOGICAL_PARENTS_LABELS if k != "all"]),
    ),
    ("relationships", "children", "all", st.sampled_from(["has", "missing"])),
    ("relationships", "partners", "all", st.sampled_from(["has", "missing"])),
    ("relationships", "siblings", "all", st.sampled_from(["has_biological", "has", "missing"])),
    (
        "dna_clusters",
        "profile_existence",
        "all",
        st.sampled_from([k for k in FILTER_DNA_PROFILE_LABELS if k != "all"]),
    ),
    ("dna_clusters", "dna_match_person_id", None, _id),
    ("dna_clusters", "cluster_name", "", _active_text),
    (
        "research",
        "cases",
        "all",
        st.sampled_from([k for k in RESEARCH_CASES_LABELS if k != "all"]),
    ),
    (
        "research",
        "status",
        "all",
        st.sampled_from([k for k in RESEARCH_STATUS_FILTER_LABELS if k != "all"]),
    ),
    (
        "research",
        "actions",
        "all",
        st.sampled_from([k for k in RESEARCH_ACTIONS_LABELS if k != "all"]),
    ),
]


@dataclass(frozen=True)
class Mutation:
    """One step: set a field, set an ancestor/descendant person, add or remove a condition."""

    kind: str  # "set_field" | "set_relation" | "add_condition" | "remove_condition"
    tab: str = ""
    field_name: str = ""
    value: Any = None
    index: int = 0  # remove_condition: reduced modulo the current list length


@st.composite
def field_mutations(draw: st.DrawFn) -> Mutation:
    tab, name, neutral, active = draw(st.sampled_from(_FIELD_TARGETS))
    value = draw(st.one_of(st.just(neutral), active))
    return Mutation("set_field", tab, name, value)


@st.composite
def relation_mutations(draw: st.DrawFn) -> Mutation:
    name = draw(st.sampled_from(["ancestor_filter", "descendant_filter"]))
    return Mutation("set_relation", "relationships", name, draw(_optional_id))


add_condition_mutations = st.just(Mutation("add_condition"))
remove_condition_mutations = st.integers(0, MAXIMUM_EVENT_CONDITIONS - 1).map(
    lambda i: Mutation("remove_condition", index=i)
)

mutations = st.one_of(
    field_mutations(),
    relation_mutations(),
    add_condition_mutations,
    remove_condition_mutations,
)
mutation_sequences = st.lists(mutations, min_size=0, max_size=30)


def apply_mutation(model: FilterModel, mutation: Mutation) -> None:
    """Apply ``mutation`` to ``model`` in place (no-op if it cannot apply)."""
    if mutation.kind == "set_field":
        setattr(getattr(model, mutation.tab), mutation.field_name, mutation.value)
    elif mutation.kind == "set_relation":
        relation: PersonRelationFilter = getattr(model.relationships, mutation.field_name)
        relation.person_id = mutation.value
    elif mutation.kind == "add_condition":
        model.events_places.add_condition()
    elif mutation.kind == "remove_condition":
        conditions = model.events_places.conditions
        if conditions:
            model.events_places.remove_condition(mutation.index % len(conditions))
    else:
        raise ValueError(f"Unknown mutation kind: {mutation.kind}")


def apply_mutations(model: FilterModel, steps: list[Mutation]) -> FilterModel:
    """Apply all ``steps`` in order to ``model`` and return it."""
    for step in steps:
        apply_mutation(model, step)
    return model


__all__ = [
    "Mutation",
    "apply_mutation",
    "apply_mutations",
    "dna_cluster_settings",
    "event_condition_lists",
    "event_conditions",
    "events_places_settings",
    "filter_models",
    "general_settings",
    "mutation_sequences",
    "mutations",
    "person_relation_filters",
    "relationship_settings",
    "research_settings",
]
