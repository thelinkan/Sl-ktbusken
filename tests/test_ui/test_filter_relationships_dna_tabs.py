"""GUI tests for RelationshipsTab and DnaClustersTab (extend-filter task 8.8).

Covers Requirements 17.3, 17.15, 18.4, 18.5, 18.14, 21.4, 25.4, 25.7.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt, QStringListModel
from PySide6.QtWidgets import QApplication, QCompleter

from slaktbusken.model.filtering.filter_model import (
    DnaClusterSettings,
    PersonRelationFilter,
    RelationshipSettings,
)
from slaktbusken.model.person import Name, Person
from slaktbusken.ui import swedish_locale as sv
from slaktbusken.ui.dialogs.filter_dialog.dna_clusters_tab import (
    CLUSTER_MAX_LENGTH,
    DnaClustersTab,
)
from slaktbusken.ui.dialogs.filter_dialog.relationships_tab import RelationshipsTab

COMBOS = ("biological_parents", "children", "partners", "siblings")


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _persons() -> list[Person]:
    return [
        Person(id="p1", sex="M", names=[Name(type="birth", given="Erik", surname="Andersson")]),
        Person(id="p2", sex="F", names=[Name(type="birth", given="Anna", surname="Svensson")]),
        Person(id="p3", sex="M", names=[Name(type="birth", given="Karl", surname="Johansson")]),
    ]


def _offered_ids(selector) -> set[str]:
    return set(selector._search._name_to_id.values())


def _pick(selector, person_id: str) -> None:
    """Simulate choosing a person from the completer popup."""
    name = next(n for n, i in selector._search._name_to_id.items() if i == person_id)
    selector._search._on_completer_activated(name)


def _legacy_cluster_completer(names: list[str]) -> QCompleter:
    """Frozen copy of the pre-0.4.0 filter dialog's cluster completer setup."""
    completer = QCompleter([])
    completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    completer.setFilterMode(Qt.MatchFlag.MatchContains)
    completer.setModel(QStringListModel(names, completer))
    return completer


def _completions(completer, prefix: str) -> list[str]:
    completer.setCompletionPrefix(prefix)
    model = completer.completionModel()
    return [model.index(r, 0).data() for r in range(completer.completionCount())]


def _count(tab):
    tab.emitted = 0
    tab.changed.connect(lambda: setattr(tab, "emitted", tab.emitted + 1))
    return tab


@pytest.fixture
def rel():
    t = RelationshipsTab(RelationshipSettings())
    t.show()
    t.set_persons(_persons())
    return _count(t)


@pytest.fixture
def dna():
    t = DnaClustersTab(DnaClusterSettings())
    t.show()
    t.set_persons(_persons(), {"p1", "p3"})
    return _count(t)


class TestRelationshipsDefaults:
    def test_defaults(self, rel):
        for attr in COMBOS:
            assert rel._combos[attr].currentData() == "all"
            assert rel._combos[attr].currentText() == "Alla"
        for sec in (rel._ancestor, rel._descendant):
            assert not sec.adoptive.isChecked()
            assert not sec.foster.isChecked()
            assert sec.selector.person_id() is None
            assert not sec.selector.is_missing()
        assert rel._settings.active_conditions() == []


class TestSiblingsOptions:
    def test_siblings_combo_has_four_options(self, rel):
        combo = rel._combos["siblings"]
        assert [(combo.itemData(i), combo.itemText(i)) for i in range(combo.count())] == [
            ("all", "Alla"),
            ("has_biological", "Har biologiska"),
            ("has", "Har biologiska, adoptiv och/eller foster"),
            ("missing", "Saknar"),
        ]

    @pytest.mark.parametrize("attr", ("children", "partners"))
    def test_children_and_partners_keep_three_options(self, rel, attr):
        combo = rel._combos[attr]
        assert [(combo.itemData(i), combo.itemText(i)) for i in range(combo.count())] == [
            ("all", "Alla"),
            ("has", "Har"),
            ("missing", "Saknar"),
        ]

    def test_selecting_has_biological_writes_key(self, rel):
        combo = rel._combos["siblings"]
        combo.setCurrentIndex(combo.findData("has_biological"))
        assert rel._settings.siblings == "has_biological"


class TestRelationshipsWrites:
    @pytest.mark.parametrize("attr", COMBOS)
    def test_combo_writes_and_emits(self, rel, attr):
        combo = rel._combos[attr]
        combo.setCurrentIndex(combo.count() - 1)
        assert getattr(rel._settings, attr) == combo.currentData() != "all"
        assert rel.emitted == 1

    @pytest.mark.parametrize("which", ("ancestor_filter", "descendant_filter"))
    def test_section_writes_and_emits(self, rel, which):
        sec = rel._ancestor if which == "ancestor_filter" else rel._descendant
        relation = getattr(rel._settings, which)
        _pick(sec.selector, "p2")
        assert relation.person_id == "p2"
        sec.adoptive.setChecked(True)
        assert relation.include_adoptive is True
        sec.foster.setChecked(True)
        assert relation.include_foster is True
        assert rel.emitted == 3

    def test_clearing_person_writes_none(self, rel):
        _pick(rel._ancestor.selector, "p1")
        rel._ancestor.selector._search.clear_selection()
        assert rel._settings.ancestor_filter.person_id is None

    def test_checkboxes_independent(self, rel):
        rel._ancestor.adoptive.setChecked(True)
        assert not rel._ancestor.foster.isChecked()
        assert not rel._descendant.adoptive.isChecked()
        rel._descendant.foster.setChecked(True)
        assert rel._settings.ancestor_filter.include_foster is False
        assert rel._settings.descendant_filter.include_adoptive is False
        rel._ancestor.adoptive.setChecked(False)
        assert rel._settings.descendant_filter.include_foster is True


class TestRelationshipsLoad:
    def test_load_from_does_not_emit_and_shows_values(self, rel):
        s = RelationshipSettings(
            biological_parents="has_both",
            children="has",
            ancestor_filter=PersonRelationFilter("p1", True, False),
            descendant_filter=PersonRelationFilter("p3", False, True),
        )
        rel.load_from(s)
        assert rel.emitted == 0
        assert rel._combos["biological_parents"].currentData() == "has_both"
        assert rel._combos["children"].currentData() == "has"
        assert rel._ancestor.adoptive.isChecked() and not rel._ancestor.foster.isChecked()
        assert rel._descendant.foster.isChecked()
        assert rel._ancestor.selector.person_id() == "p1"
        assert rel._descendant.selector.person_id() == "p3"
        assert rel._settings is s

    def test_unknown_option_falls_back_to_all(self, rel):
        rel.load_from(RelationshipSettings(siblings="zzz"))
        assert rel._combos["siblings"].currentData() == "all"

    def test_both_selectors_offer_all_persons(self, rel):
        assert _offered_ids(rel._ancestor.selector) == {"p1", "p2", "p3"}
        assert _offered_ids(rel._descendant.selector) == {"p1", "p2", "p3"}


class TestRelationshipsMissingPerson:
    def test_unresolved_person_is_shown_and_kept(self, rel):
        s = RelationshipSettings(
            ancestor_filter=PersonRelationFilter("gone", False, False),
            descendant_filter=PersonRelationFilter("p1", False, False),
        )
        rel.load_from(s)
        rel.set_persons(_persons())
        anc = rel._ancestor.selector
        assert anc.is_missing()
        assert anc.missing_text() == sv.FILTER_MISSING_PERSON == "(saknad person)"
        assert anc._missing_label.isVisible()
        assert s.ancestor_filter.person_id == "gone"
        assert not rel._descendant.selector.is_missing()
        assert rel.emitted == 0

    def test_missing_cleared_when_person_picked(self, rel):
        rel.load_from(RelationshipSettings(ancestor_filter=PersonRelationFilter("gone")))
        _pick(rel._ancestor.selector, "p2")
        assert not rel._ancestor.selector.is_missing()
        assert rel._settings.ancestor_filter.person_id == "p2"


class TestRelationshipsFocus:
    @pytest.mark.parametrize("attr", COMBOS)
    def test_focus_combo(self, rel, attr):
        rel.focus_field(f"relationships.{attr}")
        assert rel._combos[attr].hasFocus()

    @pytest.mark.parametrize("name", ("ancestor", "descendant"))
    def test_focus_selector(self, rel, name):
        rel.focus_field(f"relationships.{name}")
        sec = rel._ancestor if name == "ancestor" else rel._descendant
        assert sec.selector.hasFocus() or sec.selector.isAncestorOf(
            QApplication.focusWidget()
        )

    def test_unknown_hint_does_nothing(self, rel):
        rel.focus_field("relationships.children")
        rel.focus_field("relationships.nope")
        assert rel._combos["children"].hasFocus()


class TestDnaDefaults:
    def test_defaults(self, dna):
        assert dna._profile.currentData() == "all"
        assert dna._profile.currentText() == "Alla"
        assert dna._match.person_id() is None
        assert dna._cluster.text() == ""
        assert dna._settings.active_conditions() == []

    def test_cluster_field_properties(self, dna):
        assert dna._cluster.maxLength() == CLUSTER_MAX_LENGTH == 100
        assert dna._cluster.placeholderText() == sv.FILTER_CLUSTER_PLACEHOLDER


class TestDnaWrites:
    def test_profile_writes_and_emits(self, dna):
        dna._profile.setCurrentIndex(dna._profile.count() - 1)
        assert dna._settings.profile_existence == dna._profile.currentData() != "all"
        assert dna.emitted == 1

    def test_match_writes_and_emits(self, dna):
        _pick(dna._match, "p1")
        assert dna._settings.dna_match_person_id == "p1"
        dna._match._search.clear_selection()
        assert dna._settings.dna_match_person_id is None
        assert dna.emitted == 2

    def test_cluster_writes_and_emits(self, dna):
        dna._cluster.setText("Kluster A")
        dna._cluster.textEdited.emit("Kluster A")
        assert dna._settings.cluster_name == "Kluster A"
        assert dna.emitted == 1

    def test_whitespace_cluster_is_neutral(self, dna):
        dna._cluster.textEdited.emit("   ")
        assert dna._settings.active_conditions() == []


class TestDnaMatchCandidates:
    def test_only_persons_with_profile_offered(self, dna):
        assert _offered_ids(dna._match) == {"p1", "p3"}

    def test_candidates_replaced_on_refresh(self, dna):
        dna.set_persons(_persons(), {"p2"})
        assert _offered_ids(dna._match) == {"p2"}

    def test_no_profiles_offers_nobody(self, dna):
        dna.set_persons(_persons(), set())
        assert _offered_ids(dna._match) == set()


class TestDnaLoad:
    def test_load_from_does_not_emit_and_shows_values(self, dna):
        s = DnaClusterSettings("has", "p3", "Klu")
        dna.load_from(s)
        assert dna.emitted == 0
        assert dna._profile.currentData() == "has"
        assert dna._match.person_id() == "p3"
        assert dna._cluster.text() == "Klu"
        assert dna._settings is s

    def test_unknown_profile_falls_back_to_all(self, dna):
        dna.load_from(DnaClusterSettings(profile_existence="zzz"))
        assert dna._profile.currentData() == "all"

    def test_match_without_profile_is_missing_and_kept(self, dna):
        s = DnaClusterSettings(dna_match_person_id="p2")  # p2 has no profile
        dna.load_from(s)
        assert dna._match.is_missing()
        assert dna._match.missing_text() == "(saknad person)"
        assert dna._match._missing_label.isVisible()
        assert s.dna_match_person_id == "p2"
        assert dna.emitted == 0

    def test_deleted_person_is_missing_and_kept_after_set_persons(self, dna):
        s = DnaClusterSettings(dna_match_person_id="gone")
        dna.load_from(s)
        dna.set_persons(_persons(), {"p1", "p3"})
        assert dna._match.is_missing()
        assert s.dna_match_person_id == "gone"


class TestClusterAutocomplete:
    NAMES = ["Alfa Kluster", "Beta klusterX", "Gamma", "kluster delta"]

    @pytest.mark.parametrize("prefix", ["kluster", "KLUSTER", "am", "x", "zzz", ""])
    def test_suggestions_equal_legacy(self, dna, prefix):
        legacy = _legacy_cluster_completer(list(self.NAMES))
        dna.set_cluster_names(list(self.NAMES))
        new = _completions(dna._cluster_completer, prefix)
        old = _completions(legacy, prefix)
        assert new == old
        if prefix == "kluster":
            assert set(new) == {"Alfa Kluster", "Beta klusterX", "kluster delta"}

    def test_names_can_be_replaced(self, dna):
        dna.set_cluster_names(["Ett"])
        dna.set_cluster_names(["Två"])
        assert _completions(dna._cluster_completer, "e") == []
        assert _completions(dna._cluster_completer, "två") == ["Två"]

    def test_completer_settings_match_legacy(self, dna):
        a = dna._cluster_completer
        assert a.caseSensitivity() == Qt.CaseSensitivity.CaseInsensitive
        assert a.filterMode() == Qt.MatchFlag.MatchContains


class TestDnaFocus:
    def test_focus_profile(self, dna):
        dna.focus_field("dna_clusters.profile")
        assert dna._profile.hasFocus()

    def test_focus_cluster(self, dna):
        dna.focus_field("dna_clusters.cluster")
        assert dna._cluster.hasFocus()

    def test_focus_match(self, dna):
        dna.focus_field("dna_clusters.match")
        assert dna._match.hasFocus() or dna._match.isAncestorOf(
            QApplication.focusWidget()
        )

    def test_unknown_hint_does_nothing(self, dna):
        dna.focus_field("dna_clusters.cluster")
        dna.focus_field("dna_clusters.nope")
        assert dna._cluster.hasFocus()
