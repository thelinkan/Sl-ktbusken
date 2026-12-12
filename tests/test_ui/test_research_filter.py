"""Tests for the person list research filters (task 11.4)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import (
    FilterModel,
    GeneralSettings,
    ResearchSettings,
)
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData
from slaktbusken.model.research_case import (
    ResearchAction,
    ResearchCase,
    ResearchEntityLink,
)
from slaktbusken.ui.dialogs.filter_dialog.research_cases_tab import ResearchCasesTab


def _person(person_id: str, given: str, surname: str = "Test") -> Person:
    return Person(id=person_id, sex="M", names=[Name(type="birth", given=given, surname=surname)])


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
    """Five persons covering every research situation.

    anna  - no research at all
    bo    - one open case, a pending action
    cia   - one closed case with only completed actions
    dag   - one open case with no actions
    eva   - closed case with a pending action AND a separate open case with a
            completed action (the same-case combination rule)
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


def _run(data: ProjectData, given: str = "", **research: str) -> list[str]:
    """Evaluate a FilterModel with the research fields (and optionally ``given``)."""
    model = FilterModel(
        general=GeneralSettings(given=given),
        research=ResearchSettings(**research),
    )
    return sorted(FilterEvaluator.evaluate(data, model))


ALL = ["person_1", "person_2", "person_3", "person_4", "person_5"]


class TestExistence:
    def test_all_is_no_filter(self, project: ProjectData) -> None:
        assert _run(project) == ALL

    def test_has(self, project: ProjectData) -> None:
        assert _run(project, cases="has") == [
            "person_2", "person_3", "person_4", "person_5",
        ]

    def test_none(self, project: ProjectData) -> None:
        assert _run(project, cases="none") == ["person_1"]

    def test_none_ignores_status_and_action(self, project: ProjectData) -> None:
        assert _run(
            project,
            cases="none",
            status="open",
            actions="pending",
        ) == ["person_1"]


class TestStatus:
    def test_open_means_at_least_one_case_not_closed(self, project: ProjectData) -> None:
        assert _run(project, status="open") == ["person_2", "person_4", "person_5"]

    def test_closed_only_requires_cases_and_all_closed(self, project: ProjectData) -> None:
        # Eva has an open case too, so she is not "closed only". Anna has no cases.
        assert _run(project, status="closed_only") == ["person_3"]


class TestActions:
    def test_pending(self, project: ProjectData) -> None:
        assert _run(project, actions="pending") == ["person_2", "person_5"]

    def test_completed(self, project: ProjectData) -> None:
        assert _run(project, actions="completed") == ["person_3", "person_5"]

    def test_no_actions_means_a_case_without_any(self, project: ProjectData) -> None:
        assert _run(project, actions="none") == ["person_4"]


class TestSameCaseRule:
    """Status and action conditions must hold for one and the same case."""

    def test_open_and_pending_needs_one_case_with_both(self, project: ProjectData) -> None:
        # Eva's pending action is on her closed case, her open case has none.
        assert _run(project, status="open", actions="pending") == ["person_2"]

    def test_closed_only_with_pending(self, project: ProjectData) -> None:
        assert _run(project, status="closed_only", actions="pending") == []

    def test_open_and_completed_matches_eva_through_her_open_case(
        self, project: ProjectData
    ) -> None:
        assert _run(project, status="open", actions="completed") == ["person_5"]


class TestOtherFilters:
    def test_existing_filters_still_work_alongside_research(self, project: ProjectData) -> None:
        assert _run(project, given="bo") == ["person_2"]
        assert _run(project, given="a", cases="has") == ["person_3", "person_4", "person_5"]
        assert _run(project, given="anna", cases="has") == []

    def test_without_research_data_nobody_has_research(self, project: ProjectData) -> None:
        project.research_cases = []
        project.research_actions = []
        assert _run(project, cases="has") == []
        assert len(_run(project, cases="none")) == 5

    def test_dangling_case_link_does_not_count(self, project: ProjectData) -> None:
        project.research_cases.append(_case("case_ghost", "open", "person_404"))
        assert "person_404" not in _run(project, cases="has")


class TestDialog:
    @pytest.fixture(scope="class")
    def qapp(self):
        return QApplication.instance() or QApplication([])

    @staticmethod
    def _select(tab: ResearchCasesTab, name: str, key: str) -> None:
        combo = tab._combos[name]
        combo.setCurrentIndex(combo.findData(key))

    def test_selection_reaches_model_and_reset_clears(self, qapp) -> None:
        model = FilterModel()
        tab = ResearchCasesTab(model.research)
        changes: list[int] = []
        tab.changed.connect(lambda: changes.append(1))

        self._select(tab, "cases", "has")
        self._select(tab, "status", "open")
        self._select(tab, "actions", "pending")
        assert changes
        assert (model.research.cases, model.research.status, model.research.actions) == (
            "has", "open", "pending",
        )

        model.research = ResearchSettings()
        tab.load_from(model.research)
        assert (model.research.cases, model.research.status, model.research.actions) == (
            "all", "all", "all",
        )
        assert [tab._combos[n].currentData() for n in ("cases", "status", "actions")] == [
            "all", "all", "all",
        ]

    def test_none_disables_and_resets_the_dependent_filters(self, qapp) -> None:
        model = FilterModel()
        tab = ResearchCasesTab(model.research)
        self._select(tab, "status", "open")
        self._select(tab, "cases", "none")
        assert not tab._combos["status"].isEnabled()
        assert tab._combos["status"].currentData() == "all"
        assert model.research.status == "all"
        assert not tab._combos["actions"].isEnabled()
        assert tab._combos["status"].toolTip() == "Gäller inte personer som saknar forskningsärenden."

        model.research = ResearchSettings()
        tab.load_from(model.research)
        assert tab._combos["status"].isEnabled()
        assert tab._combos["status"].toolTip() == ""
