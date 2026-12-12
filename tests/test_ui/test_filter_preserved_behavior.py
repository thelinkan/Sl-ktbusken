"""Regression tests for behaviour the extend-filter feature must not change (task 13.6).

Every expectation here is written out literally or computed with the frozen
legacy oracle in ``tests/test_model/legacy_filter_oracle.py``. Nothing is
compared against code that was removed from production.

Sections: counter and toggle semantics, research case filter semantics and
defaults, name/occupation/cluster filtering vs the oracle, person-id filters,
lineage flags, project file untouched by filtering, AppSettings compatibility.

**Validates: Requirements 20.3, 20.4, 20.5, 20.10, 21.1, 21.2, 21.3, 21.4,
21.5, 23.1, 23.3, 25.5**
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import copy
import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QStringListModel, Qt
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QWidget

from slaktbusken.model.dna import DnaCluster, DnaCompany, DnaMatch, DnaProfile
from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import (
    DnaClusterSettings,
    FilterModel,
    GeneralSettings,
    ResearchSettings,
)
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.model.research_case import (
    ResearchAction,
    ResearchCase,
    ResearchEntityLink,
)
from slaktbusken.persistence.app_settings_io import AppSettings, AppSettingsService
from slaktbusken.persistence.file_io import CURRENT_VERSION, FilePersistence
from slaktbusken.services.lineage_computer import LineageComputer
from slaktbusken.ui.context_menu_builder import ContextMenuBuilder
from slaktbusken.ui.dialogs.filter_dialog.dna_clusters_tab import DnaClustersTab
from slaktbusken.ui.dialogs.filter_dialog.research_cases_tab import ResearchCasesTab
from slaktbusken.ui.main_window import MainWindow
from slaktbusken.ui.person_list_panel import (
    _ROLE_IS_ANCESTOR,
    _ROLE_IS_DESCENDANT,
    PersonListPanel,
    build_person_display_list,
)
from tests.test_model.legacy_filter_oracle import FilterCriteria, filter_persons


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


# ---------------------------------------------------------------------------
# Shared data
# ---------------------------------------------------------------------------


def _person(pid, given, surname="Test", title=None, occupation=None, extra_names=()):
    names = [Name(type="birth", given=given, surname=surname)]
    names.extend(Name(type=t, given=g, surname=s) for t, g, s in extra_names)
    return Person(id=pid, sex="M", names=names, title=title, occupation=occupation)


def _general_project() -> ProjectData:
    data = ProjectData()
    data.persons = [
        _person("p1", "Anna*", "Andersson", title="Fil.Dr", occupation="Lärare"),
        _person("p2", "Bo", "Berg", title="Dr", occupation="Smed"),
        _person("p3", "Hannah Lisa", "Carlsson", occupation="smedmästare"),
        _person("p4", "Carl*", "Dahl", extra_names=[("married", "Karl*", "Ek")]),
        _person("p5", "Erik", "Ek", title="fil.dr"),
        _person("p6", "", "", None, None),
    ]
    data.dna_clusters = [
        DnaCluster(id="c1", name="Nordmark Gren", person_ids=["p1", "p2"]),
        DnaCluster(id="c2", name="östra släkten", person_ids=["p2", "p5"]),
        DnaCluster(id="c3", name="Tom", person_ids=[]),
    ]
    return data


def _oracle(data: ProjectData, **criteria) -> set[str]:
    display = build_person_display_list(
        data.persons,
        data.events,
        data.places,
        data.families,
        data.dna_clusters,
        data.dna_profiles,
        data.dna_companies,
    )
    names = {p.id: p.names for p in data.persons}
    result = filter_persons(display, FilterCriteria(**criteria), names, None)
    return {item.person_id for item in result}


def _new(data: ProjectData, general=None, dna=None) -> set[str]:
    model = FilterModel()
    if general is not None:
        model.general = general
    if dna is not None:
        model.dna_clusters = dna
    return FilterEvaluator.evaluate(data, model)


# ---------------------------------------------------------------------------
# (1) + (2) Counter, toggle texts, Show All / Show Filtered
# ---------------------------------------------------------------------------


def _panel_ctx(tmp_path: Path, data: ProjectData):
    service = AppSettingsService()
    service.SETTINGS_PATH = tmp_path / "app_settings.json"
    service._settings = AppSettings()
    project_service = SimpleNamespace(
        data=data, project_path=None, add_merge_listener=lambda fn: (lambda: None)
    )
    app = SimpleNamespace(app_settings_service=service, project_service=project_service)
    panel = PersonListPanel(app)
    counts: list[tuple[int, object]] = []
    panel.person_count_changed.connect(lambda t, f: counts.append((t, f)))
    panel.refresh()
    counts.clear()
    return panel, counts


def _shown(panel: PersonListPanel) -> list[str]:
    tree = panel._tree_widget
    return sorted(
        tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
        for i in range(tree.topLevelItemCount())
    )


def _status_text(total: int, filtered) -> str:
    stub = SimpleNamespace(_person_count_label=QLabel())
    MainWindow.update_person_count(stub, total, filtered)
    return stub._person_count_label.text()


def _title_model(text: str) -> FilterModel:
    model = FilterModel()
    model.general.title = text
    return model


class TestCounterAndToggle:
    def test_main_window_counter_texts_are_literal(self, qapp) -> None:
        assert _status_text(0, None) == "Antal personer: 0"
        assert _status_text(7, None) == "Antal personer: 7"
        assert _status_text(7, 3) == "Antal personer: 7 (3)"
        # A filter that matches nothing still shows (0), never the plain form.
        assert _status_text(7, 0) == "Antal personer: 7 (0)"

    def test_panel_counter_in_both_views(self, qapp, tmp_path) -> None:
        panel, counts = _panel_ctx(tmp_path, _general_project())
        panel.refresh()
        assert counts[-1] == (6, None)
        assert _status_text(*counts[-1]) == "Antal personer: 6"

        panel.apply_filter_model(_title_model("dr"))
        # Fil.Dr, Dr, fil.dr
        assert counts[-1] == (6, 3)
        assert _status_text(*counts[-1]) == "Antal personer: 6 (3)"

        panel._toggle_button.setChecked(False)  # Visa alla
        assert counts[-1] == (6, None)
        assert _status_text(*counts[-1]) == "Antal personer: 6"

        panel._toggle_button.setChecked(True)  # Visa filtrerade
        assert counts[-1] == (6, 3)

    def test_toggle_texts(self, qapp, tmp_path) -> None:
        panel, _ = _panel_ctx(tmp_path, _general_project())
        assert panel._toggle_button.text() == "Visa filtrerade"
        panel.apply_filter_model(_title_model("dr"))
        assert panel._toggle_button.text() == "Visa alla"
        panel._toggle_button.setChecked(False)
        assert panel._toggle_button.text() == "Visa filtrerade"
        panel._toggle_button.setChecked(True)
        assert panel._toggle_button.text() == "Visa alla"

    def test_show_all_keeps_applied_model_and_show_filtered_returns(
        self, qapp, tmp_path
    ) -> None:
        panel, _ = _panel_ctx(tmp_path, _general_project())
        panel.apply_filter_model(_title_model("dr"))
        assert _shown(panel) == ["p1", "p2", "p5"]

        panel._toggle_button.setChecked(False)
        assert _shown(panel) == ["p1", "p2", "p3", "p4", "p5", "p6"]
        assert panel._applied_filter_model.general.title == "dr"

        panel._toggle_button.setChecked(True)
        assert _shown(panel) == ["p1", "p2", "p5"]

    def test_empty_model_shows_everyone_with_plain_count(self, qapp, tmp_path) -> None:
        panel, counts = _panel_ctx(tmp_path, _general_project())
        panel.apply_filter_model(FilterModel())
        assert _shown(panel) == ["p1", "p2", "p3", "p4", "p5", "p6"]
        assert counts[-1][0] == 6


# ---------------------------------------------------------------------------
# (3) Research case filter: options, labels, dependencies, tooltip, semantics
# ---------------------------------------------------------------------------


def _combo_items(combo):
    return [(combo.itemData(i), combo.itemText(i)) for i in range(combo.count())]


class TestResearchCasesTabPreserved:
    def test_literal_options_labels_defaults_and_tooltip(self, qapp) -> None:
        settings = ResearchSettings()
        tab = ResearchCasesTab(settings)
        tab.show()
        try:
            combos = tab._combos
            assert list(combos) == ["cases", "status", "actions"]
            assert _combo_items(combos["cases"]) == [
                ("all", "Alla personer"),
                ("has", "Har forskningsärenden"),
                ("none", "Saknar forskningsärenden"),
            ]
            assert _combo_items(combos["status"]) == [
                ("all", "Alla statusar"),
                ("open", "Minst ett ej avslutat ärende"),
                ("closed_only", "Enbart avslutade ärenden"),
            ]
            assert _combo_items(combos["actions"]) == [
                ("all", "Alla åtgärder"),
                ("pending", "Minst en ej genomförd åtgärd"),
                ("completed", "Minst en genomförd åtgärd"),
                ("none", "Inga forskningsåtgärder"),
            ]
            for combo in combos.values():
                assert combo.currentIndex() == 0
                assert combo.isEnabled()
                assert combo.toolTip() == ""
            form = tab.layout().itemAt(0).layout()
            labels = [form.itemAt(i, form.ItemRole.LabelRole).widget().text() for i in range(3)]
            assert labels == ["Ärenden:", "Status:", "Åtgärder:"]
            assert (settings.cases, settings.status, settings.actions) == ("all", "all", "all")
        finally:
            tab.close()

    def test_saknar_disables_and_resets_dependents_with_tooltip(self, qapp) -> None:
        settings = ResearchSettings()
        tab = ResearchCasesTab(settings)
        tab.show()
        try:
            tab._combos["cases"].setCurrentIndex(tab._combos["cases"].findData("has"))
            tab._combos["status"].setCurrentIndex(tab._combos["status"].findData("open"))
            tab._combos["actions"].setCurrentIndex(tab._combos["actions"].findData("pending"))
            tab._combos["cases"].setCurrentIndex(tab._combos["cases"].findData("none"))
            for name in ("status", "actions"):
                combo = tab._combos[name]
                assert combo.currentIndex() == 0
                assert not combo.isEnabled()
                assert combo.toolTip() == "Gäller inte personer som saknar forskningsärenden."
            assert (settings.cases, settings.status, settings.actions) == ("none", "all", "all")

            tab._combos["cases"].setCurrentIndex(tab._combos["cases"].findData("all"))
            for name in ("status", "actions"):
                assert tab._combos[name].isEnabled()
                assert tab._combos[name].toolTip() == ""
        finally:
            tab.close()


def _case(cid, status, pid):
    return ResearchCase(
        id=cid, title=cid, status=status, primary_entity_ref=ResearchEntityLink("person", pid)
    )


def _action(aid, cid, done):
    return ResearchAction(
        id=aid, research_case_id=cid, completed_date="2026-01-01" if done else None
    )


def _research_project() -> ProjectData:
    data = ProjectData()
    data.persons = [_person(f"person_{i}", n) for i, n in enumerate("ABCDE", start=1)]
    data.research_cases = [
        _case("c2", "open", "person_2"),
        _case("c3", "closed", "person_3"),
        _case("c4", "in_progress", "person_4"),
        _case("c5a", "closed", "person_5"),
        _case("c5b", "open", "person_5"),
    ]
    data.research_actions = [
        _action("a1", "c2", False),
        _action("a2", "c3", True),
        _action("a3", "c5a", False),
        _action("a4", "c5b", True),
    ]
    return data


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({}, ["person_1", "person_2", "person_3", "person_4", "person_5"]),
        ({"cases": "has"}, ["person_2", "person_3", "person_4", "person_5"]),
        ({"cases": "none"}, ["person_1"]),
        ({"cases": "none", "status": "open", "actions": "pending"}, ["person_1"]),
        ({"status": "open"}, ["person_2", "person_4", "person_5"]),
        ({"status": "closed_only"}, ["person_3"]),
        ({"actions": "pending"}, ["person_2", "person_5"]),
        ({"actions": "completed"}, ["person_3", "person_5"]),
        ({"actions": "none"}, ["person_4"]),
        ({"status": "open", "actions": "pending"}, ["person_2"]),
        ({"status": "closed_only", "actions": "pending"}, []),
        ({"status": "open", "actions": "completed"}, ["person_5"]),
    ],
)
def test_research_semantics_literal(fields, expected) -> None:
    model = FilterModel(research=ResearchSettings(**fields))
    assert sorted(FilterEvaluator.evaluate(_research_project(), model)) == expected


# ---------------------------------------------------------------------------
# (4) Name, occupation and cluster filtering vs the frozen oracle
# ---------------------------------------------------------------------------


class TestNameFilteringAgainstOracle:
    @pytest.mark.parametrize("text", ["dr", "FIL", "Fil.Dr", "  dr ", "zzz", "."])
    def test_title(self, text) -> None:
        data = _general_project()
        assert _new(data, GeneralSettings(title=text)) == _oracle(data, title=text)

    def test_title_literal(self) -> None:
        data = _general_project()
        assert _new(data, GeneralSettings(title="fil")) == {"p1", "p5"}

    @pytest.mark.parametrize("text", ["ann", "Karl", "carl", "isa", "anna lisa", "xx", "ER"])
    def test_given_names(self, text) -> None:
        data = _general_project()
        assert _new(data, GeneralSettings(given=text)) == _oracle(data, given=text)

    def test_given_literal_any_name_record_and_star_in_data_ignored(self) -> None:
        data = _general_project()
        # married name "Karl*" of p4 matches; the marker in stored data never matters
        assert _new(data, GeneralSettings(given="karl")) == {"p4"}
        assert _new(data, GeneralSettings(given="ann")) == {"p1", "p3"}
        assert _new(data, GeneralSettings(given="a*")) == _new(data, GeneralSettings(given="a"))

    def test_documented_difference_star_stripped_from_search_text(self) -> None:
        """New in 0.4.0: ``*`` in the search text is ignored (the oracle keeps it)."""
        data = _general_project()
        starred = _new(data, GeneralSettings(given="*ann*"))
        assert starred == _new(data, GeneralSettings(given="ann")) == _oracle(data, given="ann")
        # The oracle would find nothing, because stored names never contain "*".
        assert _oracle(data, given="*ann*") == set()

    @pytest.mark.parametrize("text", ["ek", "Berg", "ls", "DAHL", "nobody"])
    def test_surname(self, text) -> None:
        data = _general_project()
        assert _new(data, GeneralSettings(surname=text)) == _oracle(data, surname=text)

    def test_surname_literal_any_name_record(self) -> None:
        data = _general_project()
        assert _new(data, GeneralSettings(surname="ek")) == {"p4", "p5"}

    @pytest.mark.parametrize("text", ["smed", "LÄRARE", "mäst", "x", " smed "])
    def test_occupation(self, text) -> None:
        data = _general_project()
        assert _new(data, GeneralSettings(occupation=text)) == _oracle(data, occupation=text)

    def test_occupation_literal(self) -> None:
        data = _general_project()
        assert _new(data, GeneralSettings(occupation="smed")) == {"p2", "p3"}

    def test_combined_fields_use_and(self) -> None:
        data = _general_project()
        general = GeneralSettings(title="dr", surname="e", occupation="smed")
        assert _new(data, general) == _oracle(data, title="dr", surname="e", occupation="smed")
        assert _new(data, general) == {"p2"}

    def test_empty_general_returns_everyone(self) -> None:
        data = _general_project()
        assert _new(data, GeneralSettings()) == {"p1", "p2", "p3", "p4", "p5", "p6"}
        assert _oracle(data) == {"p1", "p2", "p3", "p4", "p5", "p6"}


class TestClusterFilter:
    @pytest.mark.parametrize("text", ["nord", "ÖSTRA", "gren", "släkt", "tom", "x", " nord "])
    def test_cluster_name_substring_vs_oracle(self, text) -> None:
        data = _general_project()
        got = _new(data, dna=DnaClusterSettings(cluster_name=text))
        assert got == _oracle(data, cluster=text)

    def test_cluster_literal(self) -> None:
        data = _general_project()
        assert _new(data, dna=DnaClusterSettings(cluster_name="nord")) == {"p1", "p2"}
        # case-insensitive substring over every cluster a person belongs to
        assert _new(data, dna=DnaClusterSettings(cluster_name="ÖSTRA")) == {"p2", "p5"}
        assert _new(data, dna=DnaClusterSettings(cluster_name="tom")) == set()

    def test_autocomplete_behaviour(self, qapp) -> None:
        tab = DnaClustersTab(DnaClusterSettings())
        tab.set_cluster_names(["Nordmark Gren", "östra släkten", "Tom"])
        completer = tab._cluster_completer
        assert completer.caseSensitivity() == Qt.CaseSensitivity.CaseInsensitive
        assert completer.filterMode() == Qt.MatchFlag.MatchContains
        assert tab._cluster.completer() is completer
        assert isinstance(completer.model(), QStringListModel)
        assert completer.model().stringList() == ["Nordmark Gren", "östra släkten", "Tom"]
        assert tab._cluster.maxLength() == 100
        completer.setCompletionPrefix("GREN")  # contains match, any case
        assert completer.completionCount() == 1
        assert completer.currentCompletion() == "Nordmark Gren"
        completer.setCompletionPrefix("ö")
        assert completer.currentCompletion() == "östra släkten"

    def test_cluster_edit_reaches_model(self, qapp) -> None:
        settings = DnaClusterSettings()
        tab = DnaClustersTab(settings)
        tab._cluster.textEdited.emit("nord")
        assert settings.cluster_name == "nord"


# ---------------------------------------------------------------------------
# (5) Person-id filters
# ---------------------------------------------------------------------------


class TestPersonIdFilters:
    """DNA-match and source actions go through the applied FilterModel."""

    @staticmethod
    def _with_dna(data: ProjectData) -> ProjectData:
        data.dna_profiles = [
            DnaProfile(id="d2", person_id="p2", company_id="c", test_type="autosomal"),
            DnaProfile(id="d4", person_id="p4", company_id="c", test_type="autosomal"),
        ]
        data.dna_matches = [DnaMatch(id="m1", profile1_id="d2", profile2_id="d4")]
        return data

    @staticmethod
    def _fake_app(panel, data):
        return SimpleNamespace(
            project_service=SimpleNamespace(data=data),
            main_window=SimpleNamespace(person_list_panel=panel),
        )

    def test_dna_action_and_toggle(self, qapp, tmp_path) -> None:
        from slaktbusken.app import Application

        data = self._with_dna(_general_project())
        panel, counts = _panel_ctx(tmp_path, data)
        Application._handle_filter_dna_matches(self._fake_app(panel, data), "p4")
        assert _shown(panel) == ["p2", "p4"]
        assert counts[-1] == (6, 2)
        assert panel._toggle_button.text() == "Visa alla"
        assert panel._filter_button.text() == "Filter... ✓"
        panel._toggle_button.setChecked(False)
        assert len(_shown(panel)) == 6
        assert counts[-1] == (6, None)

    def test_dna_action_selects_person(self, qapp, tmp_path) -> None:
        from slaktbusken.app import Application

        data = self._with_dna(_general_project())
        panel, _ = _panel_ctx(tmp_path, data)
        Application._handle_filter_dna_matches(self._fake_app(panel, data), "p4")
        assert _shown(panel) == ["p2", "p4"]
        assert panel.get_selected_person_id() == "p4"

    def test_dna_action_replaces_applied_filter_model(self, qapp, tmp_path) -> None:
        from slaktbusken.app import Application

        data = self._with_dna(_general_project())
        panel, counts = _panel_ctx(tmp_path, data)
        panel.apply_filter_model(_title_model("dr"))
        Application._handle_filter_dna_matches(self._fake_app(panel, data), "p2")
        assert _shown(panel) == ["p2", "p4"]
        assert counts[-1] == (6, 2)
        assert panel._applied_filter_model.general.title == ""
        assert panel._applied_filter_model.dna_clusters.dna_match_person_id == "p2"
        assert panel._filter_button.text() == "Filter... ✓"
    def test_context_menu_entry_is_unchanged(self, qapp) -> None:
        parent = QWidget()
        menu = ContextMenuBuilder().build_person_menu("p1", None, parent)
        entries = {a.text(): a.data() for a in menu.actions() if not a.isSeparator()}
        assert entries["Filtrera på DNA-träffar"] == ("filter_dna_matches", "p1")
        assert isinstance(menu, QMenu)


# ---------------------------------------------------------------------------
# (6) Lineage flags
# ---------------------------------------------------------------------------


def _lineage_project() -> ProjectData:
    """gp -> father -> main -> child -> grandchild, plus a foster child and a cycle-free sibling."""
    data = ProjectData()
    data.project = ProjectMetadata(title="L", main_person_id="main")
    ids = ["gp", "father", "mother", "main", "sib", "child", "grandchild", "foster", "other"]
    data.persons = [_person(i, i.capitalize(), "Fam") for i in ids]
    data.families = [
        Family("f0", [FamilyPartner("gp", "partner")], ["father"]),
        Family(
            "f1",
            [FamilyPartner("father", "partner"), FamilyPartner("mother", "partner")],
            ["main", "sib"],
        ),
        Family(
            "f2",
            [FamilyPartner("main", "partner")],
            ["child", "foster"],
            parent_child_links=[
                ParentChildLink("child", "main", "biological"),
                ParentChildLink("foster", "main", "foster"),
            ],
        ),
        Family("f3", [FamilyPartner("child", "partner")], ["grandchild"]),
    ]
    return data


class TestLineage:
    def test_computer_excludes_start_and_follows_every_parentage_type(self) -> None:
        computer = LineageComputer(_lineage_project())
        assert computer.get_ancestors("main") == {"father", "mother", "gp"}
        assert computer.get_descendants("main") == {"child", "foster", "grandchild"}
        assert "main" not in computer.get_ancestors("main")
        assert "main" not in computer.get_descendants("main")
        assert computer.get_ancestors("gp") == set()
        assert computer.get_descendants("grandchild") == set()

    def test_computer_survives_cycle_without_including_start(self) -> None:
        data = ProjectData()
        data.persons = [_person("a", "A"), _person("b", "B")]
        data.families = [
            Family("f1", [FamilyPartner("a", "partner")], ["b"]),
            Family("f2", [FamilyPartner("b", "partner")], ["a"]),
        ]
        computer = LineageComputer(data)
        assert computer.get_ancestors("a") == {"b"}
        assert computer.get_descendants("a") == {"b"}

    def test_display_list_flags(self) -> None:
        data = _lineage_project()
        computer = LineageComputer(data)
        display = build_person_display_list(
            data.persons,
            data.events,
            data.places,
            data.families,
            ancestor_ids=computer.get_ancestors("main"),
            descendant_ids=computer.get_descendants("main"),
        )
        flags = {d.person_id: (d.is_ancestor, d.is_descendant) for d in display}
        assert flags["main"] == (False, False)
        assert flags["gp"] == (True, False)
        assert flags["father"] == (True, False)
        assert flags["child"] == (False, True)
        assert flags["foster"] == (False, True)
        assert flags["grandchild"] == (False, True)
        assert flags["sib"] == (False, False)
        assert flags["other"] == (False, False)

    def test_panel_flags_unchanged_and_independent_of_filter(self, qapp, tmp_path) -> None:
        data = _lineage_project()
        panel, _ = _panel_ctx(tmp_path, data)

        def roles() -> dict[str, tuple[bool, bool]]:
            tree = panel._tree_widget
            out = {}
            for i in range(tree.topLevelItemCount()):
                item = tree.topLevelItem(i)
                out[item.data(0, Qt.ItemDataRole.UserRole)] = (
                    bool(item.data(0, _ROLE_IS_ANCESTOR)),
                    bool(item.data(0, _ROLE_IS_DESCENDANT)),
                )
            return out

        before = roles()
        assert before["gp"] == (True, False)
        assert before["grandchild"] == (False, True)
        assert before["main"] == (False, False)

        model = FilterModel()
        model.general.surname = "fam"
        panel.apply_filter_model(model)
        after = roles()
        assert after == before


# ---------------------------------------------------------------------------
# (7) Project data and file format are not touched by filtering
# ---------------------------------------------------------------------------


def _decoded(data: ProjectData) -> bytes:
    """Serialized project JSON bytes (the gzip header holds a timestamp)."""
    return gzip.decompress(FilePersistence.encode(data))


class TestProjectFileUnchanged:
    def _project(self) -> ProjectData:
        data = _general_project()
        data.project = ProjectMetadata(title="Filtertest", main_person_id="p1")
        data.dna_companies = [DnaCompany(id="co1", name="Firma")]
        data.dna_profiles = [
            DnaProfile(id="pr1", person_id="p1", company_id="co1", test_type="autosomal")
        ]
        return data

    def test_evaluating_a_filter_does_not_change_saved_bytes(self) -> None:
        data = self._project()
        before = _decoded(data)
        snapshot = copy.deepcopy(data)

        model = FilterModel()
        model.general.given = "ann"
        model.general.title = "dr"
        model.dna_clusters.cluster_name = "nord"
        model.research.cases = "none"
        FilterEvaluator.evaluate(data, model)

        assert _decoded(data) == before
        assert data == snapshot

    def test_applying_a_filter_in_the_panel_does_not_change_saved_bytes(
        self, qapp, tmp_path
    ) -> None:
        data = self._project()
        before = _decoded(data)
        panel, _ = _panel_ctx(tmp_path, data)
        panel.apply_filter_model(_title_model("dr"))
        panel.apply_filter_model(_title_model("dr"))
        panel._toggle_button.setChecked(False)
        assert _decoded(data) == before

    def test_saved_file_round_trips_identically_with_and_without_filter(
        self, qapp, tmp_path
    ) -> None:
        plain = self._project()
        filtered = self._project()
        panel, _ = _panel_ctx(tmp_path, filtered)
        panel.apply_filter_model(_title_model("dr"))

        path_plain = tmp_path / "plain.json.gz"
        path_filtered = tmp_path / "filtered.json.gz"
        FilePersistence.save(plain, path_plain)
        FilePersistence.save(filtered, path_filtered)

        raw_plain = gzip.decompress(path_plain.read_bytes())
        raw_filtered = gzip.decompress(path_filtered.read_bytes())
        assert raw_plain == raw_filtered
        assert FilePersistence.load(path_plain) == FilePersistence.load(path_filtered)

    def test_no_filter_state_and_format_version_unchanged(self, tmp_path) -> None:
        data = self._project()
        text = _decoded(data).decode("utf-8")
        parsed = json.loads(text)
        assert parsed["format"] == "släktbuske-file"
        assert parsed["version"] == "0.5"
        assert parsed["format_version"] == "0.5"
        assert CURRENT_VERSION == "0.5"
        assert data.version == "0.5"
        lowered = text.lower()
        for token in ("filter_model", "filtermodel", "filter_state", "filter_dialog", "splitter"):
            assert token not in lowered
        assert not [k for k in parsed if "filter" in k.lower()]


# ---------------------------------------------------------------------------
# (8) AppSettings compatibility
# ---------------------------------------------------------------------------


@pytest.fixture
def service(tmp_path: Path) -> AppSettingsService:
    svc = AppSettingsService()
    svc.SETTINGS_PATH = tmp_path / ".slaktbusken" / "app_settings.json"
    return svc


class TestAppSettingsCompatibility:
    OLD = {
        "startup_mode": "recent",
        "window_geometries": {"main": "AAEC", "PersonComparison": "BBFF"},
        "comparison_window_state": {
            "PersonComparison": {"splitter_sizes": [300, 500], "zoom": 1.25}
        },
    }

    def _write(self, service: AppSettingsService, payload: dict) -> None:
        service.SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        service.SETTINGS_PATH.write_text(json.dumps(payload), encoding="utf-8")

    def test_old_json_without_filter_dialog_state_loads(self, service) -> None:
        self._write(service, self.OLD)
        loaded = service.load()
        assert loaded.filter_dialog_state == {}
        assert loaded.window_geometries == self.OLD["window_geometries"]
        assert loaded.comparison_window_state == self.OLD["comparison_window_state"]
        assert loaded.startup_mode == "recent"

    def test_unrelated_settings_round_trip_unchanged(self, service) -> None:
        self._write(service, self.OLD)
        loaded = service.load()
        service.save(loaded)

        other = AppSettingsService()
        other.SETTINGS_PATH = service.SETTINGS_PATH
        again = other.load()
        assert again.window_geometries == self.OLD["window_geometries"]
        assert again.comparison_window_state == self.OLD["comparison_window_state"]
        assert again.startup_mode == "recent"

        # Adding filter dialog state later leaves the other entries intact.
        again.filter_dialog_state["FilterDialog"] = {"splitter_sizes": [460, 180]}
        other.save(again)
        third = AppSettingsService()
        third.SETTINGS_PATH = service.SETTINGS_PATH
        final = third.load()
        assert final.window_geometries == self.OLD["window_geometries"]
        assert final.comparison_window_state == self.OLD["comparison_window_state"]
        assert final.filter_dialog_state == {"FilterDialog": {"splitter_sizes": [460, 180]}}

    def test_defaults_when_file_missing(self, service) -> None:
        loaded = service.load()
        assert loaded.filter_dialog_state == {}
        assert loaded.window_geometries == {}
        assert loaded.comparison_window_state == {}
