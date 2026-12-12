"""Tests for the Research Cases tab evaluation (task 4.13).

Feature: extend-filter, Property 21: Research case selector combinations agree
with the existing oracle.
"""

from __future__ import annotations

import itertools

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import FilterModel, ResearchSettings
from slaktbusken.model.filtering.research_eval import (
    filter_research,
    matches_research,
)
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData
from slaktbusken.model.research_case import (
    ResearchAction,
    ResearchCase,
    ResearchEntityLink,
)
from slaktbusken.services.research_index import ResearchIndex

CASES = ("all", "has", "none")
STATUSES = ("all", "open", "closed_only")
ACTIONS = ("all", "pending", "completed", "none")
COMBINATIONS = list(itertools.product(CASES, STATUSES, ACTIONS))

CASE_STATUSES = ("open", "in_progress", "on_hold", "closed")
PERSON_IDS = ["person_1", "person_2", "person_3"]


# ---------------------------------------------------------------------------
# Independent reference of the documented semantics
# ---------------------------------------------------------------------------


def _oracle(
    person_id: str,
    cases_sel: str,
    status_sel: str,
    actions_sel: str,
    cases: list[ResearchCase],
    actions: list[ResearchAction],
    use_index: bool = True,
) -> bool:
    """Reference decision, written straight from the documented rules."""
    linked: list[ResearchCase] = []
    if use_index:
        for case in cases:
            links = ([case.primary_entity_ref] if case.primary_entity_ref else []) + list(
                case.linked_entities
            )
            if any(l.entity_type == "person" and l.entity_id == person_id for l in links):
                linked.append(case)

    if cases_sel == "none":
        return len(linked) == 0
    if cases_sel == "all" and status_sel == "all" and actions_sel == "all":
        return True

    # Status "closed_only" is a property of the whole person: every case closed.
    if status_sel == "closed_only" and any(c.status != "closed" for c in linked):
        return False

    for case in linked:
        own = [a for a in actions if a.research_case_id == case.id]
        if status_sel == "open" and case.status == "closed":
            continue
        if status_sel == "closed_only" and case.status != "closed":
            continue
        if actions_sel == "pending" and not any(a.completed_date is None for a in own):
            continue
        if actions_sel == "completed" and not any(a.completed_date is not None for a in own):
            continue
        if actions_sel == "none" and own:
            continue
        return True
    return False


# ---------------------------------------------------------------------------
# Fixtures (same data as tests/test_ui/test_research_filter.py)
# ---------------------------------------------------------------------------


def _person(person_id: str, given: str) -> Person:
    return Person(id=person_id, sex="M", names=[Name(type="birth", given=given, surname="Test")])


def _case(case_id: str, status: str, person_id: str) -> ResearchCase:
    return ResearchCase(
        id=case_id,
        title=case_id,
        status=status,
        primary_entity_ref=ResearchEntityLink("person", person_id),
    )


def _action(action_id: str, case_id: str, done: bool) -> ResearchAction:
    return ResearchAction(
        id=action_id,
        research_case_id=case_id,
        completed_date="2026-01-01" if done else None,
    )


@pytest.fixture
def project() -> ProjectData:
    """anna: none; bo: open+pending; cia: closed+completed; dag: no actions;
    eva: closed case with pending action plus open case with completed action.
    """
    data = ProjectData()
    data.persons = [
        _person("person_1", "Anna"),
        _person("person_2", "Bo"),
        _person("person_3", "Cia"),
        _person("person_4", "Dag"),
        _person("person_5", "Eva"),
    ]
    data.research_cases = [
        _case("case_bo", "open", "person_2"),
        _case("case_cia", "closed", "person_3"),
        _case("case_dag", "in_progress", "person_4"),
        _case("case_eva_closed", "closed", "person_5"),
        _case("case_eva_open", "open", "person_5"),
    ]
    data.research_actions = [
        _action("action_1", "case_bo", False),
        _action("action_2", "case_cia", True),
        _action("action_3", "case_eva_closed", False),
        _action("action_4", "case_eva_open", True),
    ]
    return data


ALL = ["person_1", "person_2", "person_3", "person_4", "person_5"]

# Expectations taken from tests/test_ui/test_research_filter.py.
EXISTING_EXPECTATIONS: dict[tuple[str, str, str], list[str]] = {
    ("all", "all", "all"): ALL,
    ("has", "all", "all"): ["person_2", "person_3", "person_4", "person_5"],
    ("none", "all", "all"): ["person_1"],
    ("none", "open", "pending"): ["person_1"],
    ("all", "open", "all"): ["person_2", "person_4", "person_5"],
    ("all", "closed_only", "all"): ["person_3"],
    ("all", "all", "pending"): ["person_2", "person_5"],
    ("all", "all", "completed"): ["person_3", "person_5"],
    ("all", "all", "none"): ["person_4"],
    ("all", "open", "pending"): ["person_2"],
    ("all", "closed_only", "pending"): [],
    ("all", "open", "completed"): ["person_5"],
}


def _run(data: ProjectData, combo: tuple[str, str, str]) -> list[str]:
    ctx = EvaluationContext(data)
    result = filter_research(ctx, ResearchSettings(*combo), {p.id for p in data.persons})
    return sorted(result)


# ---------------------------------------------------------------------------
# Regression tests
# ---------------------------------------------------------------------------


class TestRegression:
    @pytest.mark.parametrize("combo", list(EXISTING_EXPECTATIONS))
    def test_existing_expectations(self, project, combo) -> None:
        assert _run(project, combo) == EXISTING_EXPECTATIONS[combo]

    def test_all_36_combinations_agree_with_oracle(self, project) -> None:
        assert len(COMBINATIONS) == 36
        for combo in COMBINATIONS:
            expected = sorted(
                p.id
                for p in project.persons
                if _oracle(
                    p.id, *combo, project.research_cases, project.research_actions
                )
            )
            assert _run(project, combo) == expected, combo

    def test_all_36_combinations_without_index(self, project) -> None:
        for combo in COMBINATIONS:
            for person in project.persons:
                assert matches_research(person.id, *combo, None) == _oracle(
                    person.id,
                    *combo,
                    project.research_cases,
                    project.research_actions,
                    use_index=False,
                ), combo

    def test_without_an_index_nobody_has_research(self, project) -> None:
        assert not any(matches_research(p.id, "has", "all", "all", None) for p in project.persons)
        assert all(matches_research(p.id, "none", "all", "all", None) for p in project.persons)
        assert all(matches_research(p.id, "all", "all", "all", None) for p in project.persons)

    def test_with_explicit_index_matches_context_index(self, project) -> None:
        index = ResearchIndex(project)
        for combo in COMBINATIONS:
            direct = sorted(p.id for p in project.persons if matches_research(p.id, *combo, index))
            assert direct == _run(project, combo), combo

    def test_dangling_case_link_does_not_count(self, project) -> None:
        project.research_cases.append(_case("case_ghost", "open", "person_404"))
        assert "person_404" not in _run(project, ("has", "all", "all"))
        assert _run(project, ("has", "all", "all")) == EXISTING_EXPECTATIONS[("has", "all", "all")]

    def test_neutral_settings_return_candidates_unchanged(self, project) -> None:
        ctx = EvaluationContext(project)
        candidates = {"person_1", "unknown"}
        assert filter_research(ctx, ResearchSettings(), candidates) == candidates

    def test_only_directly_linked_cases_count(self) -> None:
        data = ProjectData()
        data.persons = [_person("person_1", "Anna")]
        data.research_cases = [
            ResearchCase(
                id="c1",
                primary_entity_ref=ResearchEntityLink("family", "person_1"),
                linked_entities=[ResearchEntityLink("event", "person_1")],
            )
        ]
        assert _run(data, ("has", "all", "all")) == []
        assert _run(data, ("none", "all", "all")) == ["person_1"]

    def test_secondary_link_counts(self) -> None:
        data = ProjectData()
        data.persons = [_person("person_1", "Anna")]
        data.research_cases = [
            ResearchCase(
                id="c1",
                primary_entity_ref=ResearchEntityLink("person", "other"),
                linked_entities=[ResearchEntityLink("person", "person_1")],
            )
        ]
        assert _run(data, ("has", "all", "all")) == ["person_1"]


class TestActiveConditions:
    def test_neutral_has_no_conditions(self) -> None:
        assert ResearchSettings().active_conditions() == []
        assert FilterModel().total_count() == 0

    @pytest.mark.parametrize("combo", COMBINATIONS)
    def test_each_non_default_selector_counts_separately(self, combo) -> None:
        expected = sum(1 for value in combo if value != "all")
        settings_ = ResearchSettings(*combo)
        assert len(settings_.active_conditions()) == expected

        model = FilterModel()
        model.research = ResearchSettings(*combo)
        assert model.total_count() == expected
        assert model.tab_count("research") == expected


# ---------------------------------------------------------------------------
# Property 21
# ---------------------------------------------------------------------------


@st.composite
def _research_data(draw):
    case_count = draw(st.integers(0, 5))
    cases: list[ResearchCase] = []
    for i in range(case_count):
        link_pool = st.builds(
            ResearchEntityLink,
            st.sampled_from(["person", "person", "family", "event"]),
            st.sampled_from(PERSON_IDS + ["person_404"]),
        )
        cases.append(
            ResearchCase(
                id=f"case_{i}",
                status=draw(st.sampled_from(CASE_STATUSES)),
                primary_entity_ref=draw(st.one_of(st.none(), link_pool)),
                linked_entities=draw(st.lists(link_pool, max_size=2)),
            )
        )
    actions: list[ResearchAction] = []
    if cases:
        flags = draw(
            st.lists(
                st.tuples(st.integers(0, case_count - 1), st.booleans()), max_size=8
            )
        )
        for n, (case_i, done) in enumerate(flags):
            actions.append(_action(f"action_{n}", f"case_{case_i}", done))
    return cases, actions


@settings(max_examples=200, deadline=None)
@given(
    data=_research_data(),
    combo=st.sampled_from(COMBINATIONS),
)
def test_property_21_research_combinations_agree_with_oracle(data, combo) -> None:
    """Feature: extend-filter, Property 21: Research case selector combinations
    agree with the existing oracle.

    **Validates: Requirements 19.2, 19.3, 19.4, 19.10, 25.5**
    """
    cases, actions = data
    project = ProjectData()
    project.persons = [_person(pid, pid) for pid in PERSON_IDS]
    project.research_cases = cases
    project.research_actions = actions

    result = filter_research(
        EvaluationContext(project), ResearchSettings(*combo), set(PERSON_IDS)
    )
    expected = {
        pid for pid in PERSON_IDS if _oracle(pid, *combo, cases, actions)
    }
    assert result == expected
