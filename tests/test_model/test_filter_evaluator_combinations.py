"""Combination and data-change tests for FilterEvaluator (extend-filter, task 4.16).

Covers the seven combinations of Requirement 25.6 on one small project,
evaluation against unsaved in-memory changes and read-only evaluation
(Requirements 23.1, 23.2, 25.9), and the old event type checkboxes and year
ranges reproduced with Event_Conditions (Requirement 21.3).

Family tree of the fixture (pedigree collapse: Anna and Fred are cousins, so
Gustav and Greta reach Cia by two paths)::

    gustav + greta -> karl, per
    karl + lisa    -> anna
    per  + mia     -> fred
    anna + fred    -> cia
    olle           (unrelated)
"""

from __future__ import annotations

import copy

import pytest

from slaktbusken.model.dna import DnaMatch, DnaProfile
from slaktbusken.model.event import DateValue, Event, Participant, PlaceRef, SourceRef
from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.filtering.event_condition import (
    CONDITION_HAS,
    CONDITION_MISSING,
    EventCondition,
)
from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import FilterModel
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData
from slaktbusken.model.research_case import ResearchAction, ResearchCase, ResearchEntityLink

SRC = [SourceRef(source_id="s1", quality="primary")]


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _person(pid: str, occupation: str | None = None) -> Person:
    return Person(
        id=pid,
        sex="unknown",
        names=[Name(type="birth", given=pid.capitalize(), surname="Test")],
        occupation=occupation,
    )


def _ev(
    eid: str,
    type_: str,
    pids: list[str],
    year: str | None = None,
    place: str | None = None,
    sources: bool = False,
    cause: str | None = None,
) -> Event:
    return Event(
        id=eid,
        type=type_,
        participants=[Participant(person_id=p, role="principal") for p in pids],
        date=DateValue(value=year, precision="year") if year else None,
        place=PlaceRef(place_id=place) if place else None,
        source_refs=list(SRC) if sources else [],
        cause_of_death=cause,
    )


def _family(fid: str, partners: list[str], children: list[str], events: list[str] | None = None) -> Family:
    return Family(
        id=fid,
        partners=[FamilyPartner(p, "partner") for p in partners],
        children=list(children),
        parent_child_links=[ParentChildLink(c, p, "biological") for c in children for p in partners],
        event_ids=list(events or []),
    )


def _case(cid: str, status: str, person_id: str) -> ResearchCase:
    return ResearchCase(
        id=cid,
        title=cid,
        status=status,
        primary_entity_ref=ResearchEntityLink("person", person_id),
    )


def _action(aid: str, case_id: str, done: bool) -> ResearchAction:
    return ResearchAction(
        id=aid, research_case_id=case_id, completed_date="2026-01-01" if done else None
    )


@pytest.fixture
def project() -> ProjectData:
    data = ProjectData()
    data.persons = [
        _person("gustav", "Bonde"),
        _person("greta"),
        _person("karl", "bonde"),
        _person("lisa"),
        _person("per", "Bonde"),
        _person("mia"),
        _person("anna"),
        _person("fred"),
        _person("cia"),
        _person("olle"),
    ]
    data.places = [
        Place(id="pl_uppland", type="landskap", name="Uppland"),
        Place(id="pl_uppsala", type="ort", name="Uppsala", parent_place_id="pl_uppland"),
        Place(id="pl_sthlm", type="ort", name="Stockholm"),
    ]
    data.families = [
        _family("f1", ["gustav", "greta"], ["karl", "per"]),
        _family("f2", ["karl", "lisa"], ["anna"], ["m_karl"]),
        _family("f3", ["per", "mia"], ["fred"], ["m_per"]),
        _family("f4", ["anna", "fred"], ["cia"], ["m_anna"]),
    ]
    data.events = [
        # Births: gustav and mia have none.
        _ev("b_greta", "birth", ["greta"], "1805"),
        _ev("b_karl", "birth", ["karl"], "1830", "pl_uppsala", sources=True),
        _ev("b_lisa", "birth", ["lisa"], "1832", sources=True),
        _ev("b_per", "birth", ["per"], "1833"),
        _ev("b_anna", "birth", ["anna"], "1860", sources=True),
        _ev("b_fred", "birth", ["fred"], "1862"),
        _ev("b_cia", "birth", ["cia"], "1890"),
        _ev("b_olle", "birth", ["olle"], "1855"),
        # Deaths with and without cause.
        _ev("d_gustav", "death", ["gustav"], "1870", cause="Lungsot"),
        _ev("d_karl", "death", ["karl"], "1880", cause="Olycka"),
        _ev("d_per", "death", ["per"], "1885"),
        # Marriages (family events and participants).
        _ev("m_karl", "marriage", ["karl", "lisa"], "1855", "pl_uppsala"),
        _ev("m_per", "marriage", ["per", "mia"], "1858", "pl_uppsala", sources=True),
        _ev("m_anna", "marriage", ["anna", "fred"], "1885", "pl_sthlm"),
    ]
    data.dna_profiles = [
        DnaProfile(id="d_anna", person_id="anna", company_id="c", test_type="autosomal"),
        DnaProfile(id="d_cia", person_id="cia", company_id="c", test_type="autosomal"),
        DnaProfile(id="d_lisa", person_id="lisa", company_id="c", test_type="autosomal"),
        DnaProfile(id="d_olle", person_id="olle", company_id="c", test_type="autosomal"),
    ]
    data.dna_matches = [
        DnaMatch(id="x1", profile1_id="d_anna", profile2_id="d_cia"),
        DnaMatch(id="x2", profile1_id="d_lisa", profile2_id="d_anna"),
    ]
    data.research_cases = [
        _case("c_karl", "open", "karl"),
        _case("c_lisa", "closed", "lisa"),
        _case("c_per", "open", "per"),
        _case("c_olle", "open", "olle"),
    ]
    data.research_actions = [
        _action("a_karl", "c_karl", False),
        _action("a_lisa", "c_lisa", True),
        _action("a_olle", "c_olle", False),
    ]
    return data


def _has(type_: str, **kw) -> EventCondition:
    return EventCondition(condition_type=CONDITION_HAS, event_type=type_, **kw)


def _missing(type_: str) -> EventCondition:
    return EventCondition(condition_type=CONDITION_MISSING, event_type=type_)


def _evaluate(data: ProjectData, model: FilterModel) -> set[str]:
    return FilterEvaluator.evaluate(data, model)


ANCESTORS_OF_CIA = {"cia", "anna", "fred", "karl", "lisa", "per", "mia", "gustav", "greta"}
DESCENDANTS_OF_GUSTAV = {"gustav", "karl", "per", "anna", "fred", "cia"}


# ---------------------------------------------------------------------------
# The seven combinations of Requirement 25.6
# ---------------------------------------------------------------------------


def test_ancestors_of_person_who_lack_birth_event(project: ProjectData) -> None:
    model = FilterModel()
    model.relationships.ancestor_filter.person_id = "cia"
    model.events_places.conditions.append(_missing("birth"))
    assert _evaluate(project, model) == {"gustav", "mia"}


def test_ancestors_who_lack_at_least_one_biological_parent(project: ProjectData) -> None:
    model = FilterModel()
    model.relationships.ancestor_filter.person_id = "cia"
    model.relationships.biological_parents = "missing_at_least_one"
    assert _evaluate(project, model) == {"gustav", "greta", "lisa", "mia"}


def test_descendants_with_dna_match_against_another_selected_person(project: ProjectData) -> None:
    model = FilterModel()
    model.relationships.descendant_filter.person_id = "gustav"
    model.dna_clusters.dna_match_person_id = "anna"
    # Matches of anna: anna, cia and lisa; lisa is not a descendant of gustav.
    assert _evaluate(project, model) == {"anna", "cia"}


def test_born_in_period_with_birth_event_lacking_source(project: ProjectData) -> None:
    model = FilterModel()
    model.events_places.conditions.append(
        _has("birth", date_from="1850", date_to="1865", source_option="missing")
    )
    # anna (1860) has a source; olle (1855) and fred (1862) do not; per is 1833.
    assert _evaluate(project, model) == {"olle", "fred"}


def test_occupation_with_death_event_with_given_cause(project: ProjectData) -> None:
    model = FilterModel()
    model.general.occupation = "bonde"
    model.events_places.conditions.append(
        _has("death", cause_of_death_option="specific", cause_of_death_text="LUNG")
    )
    assert _evaluate(project, model) == {"gustav"}


def test_family_branch_with_research_case_filters(project: ProjectData) -> None:
    ancestors = FilterModel()
    ancestors.relationships.ancestor_filter.person_id = "cia"
    ancestors.research.status = "open"
    ancestors.research.actions = "pending"
    # olle has an open case with a pending action but is outside the branch.
    assert _evaluate(project, ancestors) == {"karl"}

    descendants = FilterModel()
    descendants.relationships.descendant_filter.person_id = "gustav"
    descendants.research.cases = "has"
    assert _evaluate(project, descendants) == {"karl", "per"}


def test_marriage_in_period_and_place_lacking_source(project: ProjectData) -> None:
    model = FilterModel()
    model.events_places.conditions.append(
        _has(
            "marriage",
            date_from="1850",
            date_to="1860",
            place_option="specific",
            place_id="pl_uppland",  # Uppsala is a descendant place
            source_option="missing",
        )
    )
    # per and mia's marriage has a source; anna and fred's is outside period/place.
    assert _evaluate(project, model) == {"karl", "lisa"}


# ---------------------------------------------------------------------------
# Requirement 23.2 / 25.9: changed in-memory data
# ---------------------------------------------------------------------------


def test_added_event_is_reflected_without_saving(project: ProjectData) -> None:
    model = FilterModel()
    model.events_places.conditions.append(_has("death"))
    before = _evaluate(project, model)
    assert "anna" not in before
    project.events.append(_ev("d_anna", "death", ["anna"], "1930"))
    assert _evaluate(project, model) == before | {"anna"}


def test_added_person_is_reflected(project: ProjectData) -> None:
    model = FilterModel()
    model.general.given = "zeb"
    assert _evaluate(project, model) == set()
    project.persons.append(_person("zeb"))
    assert _evaluate(project, model) == {"zeb"}


def test_added_relationship_is_reflected(project: ProjectData) -> None:
    model = FilterModel()
    model.relationships.ancestor_filter.person_id = "olle"
    assert _evaluate(project, model) == {"olle"}
    project.families.append(_family("f5", ["gustav", "greta"], ["olle"]))
    assert _evaluate(project, model) == {"olle", "gustav", "greta"}


def test_removed_person_disappears_and_unknown_start_gives_empty(project: ProjectData) -> None:
    model = FilterModel()
    model.relationships.ancestor_filter.person_id = "anna"
    assert "karl" in _evaluate(project, model)
    project.persons = [p for p in project.persons if p.id != "anna"]
    assert _evaluate(project, model) == set()


# ---------------------------------------------------------------------------
# Requirement 23.1: evaluation is read-only
# ---------------------------------------------------------------------------


def test_evaluation_leaves_project_data_unchanged(project: ProjectData) -> None:
    model = FilterModel()
    model.general.occupation = "bonde"
    model.events_places.place_id = "pl_uppland"
    model.events_places.conditions.append(_has("birth", date_from="1800", date_to="1900"))
    model.events_places.conditions.append(_missing("burial"))
    model.relationships.ancestor_filter.person_id = "cia"
    model.relationships.descendant_filter.person_id = "gustav"
    model.relationships.children = "has"
    model.dna_clusters.dna_match_person_id = "anna"
    model.research.cases = "has"
    snapshot = copy.deepcopy(project)
    model_snapshot = model.clone()

    _evaluate(project, model)

    assert project == snapshot
    assert model == model_snapshot
    # ProjectData has no modified (unsaved) indicator of its own; the dataclass
    # fields are the same set as before, so nothing was added by evaluation.
    assert set(vars(project)) == set(vars(snapshot))
    assert not any("modified" in name or "dirty" in name for name in vars(project))


# ---------------------------------------------------------------------------
# Requirement 21.3: old event checkboxes and year ranges as Event_Conditions
# ---------------------------------------------------------------------------


def _old_filter(data: ProjectData, **criteria) -> set[str]:
    from slaktbusken.ui.person_list_panel import build_person_display_list
    from tests.test_model.legacy_filter_oracle import FilterCriteria, filter_persons

    display = build_person_display_list(data.persons, data.events, data.places, data.families)
    return {p.person_id for p in filter_persons(display, FilterCriteria(**criteria))}


@pytest.mark.parametrize(
    ("prefix", "type_"),
    [("birth", "birth"), ("death", "death"), ("marriage", "marriage")],
)
def test_year_range_equals_old_filter_for_one_event_per_person(
    project: ProjectData, prefix: str, type_: str
) -> None:
    ranges = {"birth": ("1830", "1862"), "death": ("1875", "1890"), "marriage": ("1850", "1860")}
    year_from, year_to = ranges[prefix]
    old = _old_filter(
        project, **{f"{prefix}_year_from": year_from, f"{prefix}_year_to": year_to}
    )
    model = FilterModel()
    model.events_places.conditions.append(_has(type_, date_from=year_from, date_to=year_to))
    assert _evaluate(project, model) == old
    assert old  # the range is not vacuous


def test_open_ended_year_range_equals_old_filter(project: ProjectData) -> None:
    old = _old_filter(project, birth_year_from="1860")
    model = FilterModel()
    model.events_places.conditions.append(_has("birth", date_from="1860"))
    assert _evaluate(project, model) == old == {"anna", "fred", "cia"}


def test_event_type_checkbox_equals_has_condition(project: ProjectData) -> None:
    old = _old_filter(project, event_types={"marriage"})
    model = FilterModel()
    model.events_places.conditions.append(_has("marriage"))
    assert _evaluate(project, model) == old == {"karl", "lisa", "per", "mia", "anna", "fred"}


def _semantics_project() -> ProjectData:
    data = ProjectData()
    data.persons = [_person("a"), _person("b"), _person("c")]
    data.events = [
        _ev("e1", "birth", ["a"], "1700"),
        _ev("e2", "birth", ["a"], "1850"),
        _ev("e3", "birth", ["b"], "1850"),
        _ev("e4", "death", ["c"], "1900"),
    ]
    return data


def test_known_difference_first_event_versus_any_event() -> None:
    """Old filter looks at the first birth event only; the new one at any event."""
    data = _semantics_project()
    old = _old_filter(data, birth_year_from="1800", birth_year_to="1900")
    model = FilterModel()
    model.events_places.conditions.append(_has("birth", date_from="1800", date_to="1900"))
    new = _evaluate(data, model)
    assert old == {"b"}  # a's first birth event is 1700
    assert new == {"a", "b"}  # a's second birth event is 1850


def test_known_difference_or_versus_and_across_event_types() -> None:
    """Checked event types are OR in the old filter; separate conditions are AND."""
    data = _semantics_project()
    old = _old_filter(data, event_types={"birth", "death"})
    both = FilterModel()
    both.events_places.conditions.extend([_has("birth"), _has("death")])
    assert old == {"a", "b", "c"}
    assert _evaluate(data, both) == set()
    # The union of the single-type results reproduces the old OR result.
    union: set[str] = set()
    for type_ in ("birth", "death"):
        single = FilterModel()
        single.events_places.conditions.append(_has(type_))
        union |= _evaluate(data, single)
    assert union == old


# ---------------------------------------------------------------------------
# Start persons, pedigree collapse
# ---------------------------------------------------------------------------


def test_start_person_excluded_by_other_conditions(project: ProjectData) -> None:
    model = FilterModel()
    model.relationships.ancestor_filter.person_id = "cia"
    model.events_places.conditions.append(_has("death"))
    result = _evaluate(project, model)
    assert result == {"gustav", "karl", "per"}
    assert "cia" not in result

    descendants = FilterModel()
    descendants.relationships.descendant_filter.person_id = "gustav"
    descendants.events_places.conditions.append(_has("birth"))
    result = _evaluate(project, descendants)
    assert "gustav" not in result  # gustav has no birth event
    assert result == DESCENDANTS_OF_GUSTAV - {"gustav"}

    dna = FilterModel()
    dna.dna_clusters.dna_match_person_id = "anna"
    dna.general.given = "cia"
    assert _evaluate(project, dna) == {"cia"}


def test_start_person_included_when_nothing_excludes_it(project: ProjectData) -> None:
    model = FilterModel()
    model.relationships.ancestor_filter.person_id = "cia"
    assert _evaluate(project, model) == ANCESTORS_OF_CIA


def test_pedigree_collapse_returns_each_person_once(project: ProjectData) -> None:
    model = FilterModel()
    model.relationships.ancestor_filter.person_id = "cia"
    result = _evaluate(project, model)
    assert isinstance(result, set)
    # gustav and greta are reached through both anna and fred.
    assert result == ANCESTORS_OF_CIA
    assert len(result) == 9

    both = FilterModel()
    both.relationships.ancestor_filter.person_id = "cia"
    both.relationships.descendant_filter.person_id = "gustav"
    assert _evaluate(project, both) == ANCESTORS_OF_CIA & DESCENDANTS_OF_GUSTAV
