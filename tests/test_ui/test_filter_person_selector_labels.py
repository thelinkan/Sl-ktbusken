"""GUI tests: filter person selectors show the standard person label.

extend-filter task 18.1. Covers Requirements 17.15, 17.16, 18.5, 18.16, 23.8.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from slaktbusken.model.dna import DnaProfile
from slaktbusken.model.event import DateValue, Event, Participant
from slaktbusken.model.filtering.filter_model import (
    DnaClusterSettings,
    FilterModel,
    RelationshipSettings,
)
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData
from slaktbusken.ui.dialogs.filter_dialog.dna_clusters_tab import DnaClustersTab
from slaktbusken.ui.dialogs.filter_dialog.filter_dialog import FilterDialog
from slaktbusken.ui.dialogs.filter_dialog.relationships_tab import RelationshipsTab
from slaktbusken.ui.dialogs.filter_dialog.widgets.person_selector import (
    FilterPersonSelector,
)
from slaktbusken.ui.swedish_locale import FILTER_MISSING_PERSON


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _person(pid: str, given: str, surname: str) -> Person:
    return Person(id=pid, sex="M", names=[Name(type="birth", given=given, surname=surname)])


def _event(eid: str, etype: str, pid: str, year: str) -> Event:
    return Event(
        id=eid,
        type=etype,
        participants=[Participant(person_id=pid, role="principal")],
        date=DateValue(value=year, precision="year"),
    )


def _persons() -> list[Person]:
    return [
        _person("person_16", "Anders", "Andersson"),  # 1870-1943
        _person("person_17", "Anders", "Andersson"),  # 1808-
        _person("person_18", "Anna", "Ek"),  # no years
        _person("person_19", "Anna", "Ek"),  # no years, identical label
        Person(id="person_20", sex="U", names=[]),
    ]


def _events() -> list[Event]:
    return [
        _event("e1", "birth", "person_16", "1870"),
        _event("e2", "death", "person_16", "1943"),
        _event("e3", "birth", "person_17", "1808"),
    ]


def _labels(selector: FilterPersonSelector) -> list[str]:
    model = selector._search._completer.model()
    return [model.data(model.index(i, 0)) for i in range(model.rowCount())]


def _pick(selector: FilterPersonSelector, label: str) -> None:
    selector._search._on_completer_activated(label)


class TestSelectorLabels:
    def test_years_open_end_and_no_years(self):
        w = FilterPersonSelector()
        w.set_persons(_persons(), events=_events())
        labels = _labels(w)
        assert "Anders Andersson (1870\u20131943)" in labels
        assert "Anders Andersson (1808\u2013)" in labels
        assert "Anna Ek" in labels

    def test_no_internal_id_anywhere(self):
        w = FilterPersonSelector()
        w.set_persons(_persons(), events=_events())
        assert not any("person_" in t for t in _labels(w))
        w.set_person_id("person_19")
        assert "person_" not in w._search._line_edit.text()
        assert "[" not in "".join(_labels(w))

    def test_identical_labels_get_running_number(self):
        w = FilterPersonSelector()
        w.set_persons(_persons(), events=_events())
        labels = _labels(w)
        assert "Anna Ek" in labels and "Anna Ek #2" in labels
        assert len(set(labels)) == len(labels)

    def test_nameless_person_has_neutral_label(self):
        w = FilterPersonSelector()
        w.set_persons(_persons(), events=_events())
        assert "(namnl\u00f6s person)" in _labels(w)

    def test_without_events_only_names(self):
        w = FilterPersonSelector()
        w.set_persons(_persons())
        assert "Anders Andersson" in _labels(w)

    def test_selecting_by_label_stores_the_right_id(self):
        w = FilterPersonSelector()
        w.set_persons(_persons(), events=_events())
        seen: list = []
        w.person_changed.connect(seen.append)
        _pick(w, "Anders Andersson (1808\u2013)")
        assert w.person_id() == "person_17" and seen == ["person_17"]
        _pick(w, "Anna Ek #2")
        assert w.person_id() == "person_19"

    def test_set_person_id_shows_label_in_field(self):
        w = FilterPersonSelector()
        w.set_persons(_persons(), events=_events())
        w.set_person_id("person_16")
        assert w._search._line_edit.text() == "Anders Andersson (1870\u20131943)"

    def test_missing_person_still_indicated(self):
        w = FilterPersonSelector()
        w.set_persons(_persons(), events=_events())
        w.set_person_id("gone")
        assert w.is_missing() and w.person_id() == "gone"
        assert w.missing_text() == FILTER_MISSING_PERSON


class TestTabs:
    def test_relationships_tab_labels_with_years(self):
        tab = RelationshipsTab(RelationshipSettings())
        tab.set_persons(_persons(), _events())
        for sel in (tab._ancestor.selector, tab._descendant.selector):
            assert "Anders Andersson (1870\u20131943)" in _labels(sel)
            assert not any("person_" in t for t in _labels(sel))

    def test_relationships_selection_writes_id_into_model(self):
        settings = RelationshipSettings()
        tab = RelationshipsTab(settings)
        tab.set_persons(_persons(), _events())
        _pick(tab._ancestor.selector, "Anders Andersson (1808\u2013)")
        assert settings.ancestor_filter.person_id == "person_17"

    def test_dna_tab_restricted_and_labelled(self):
        settings = DnaClusterSettings()
        tab = DnaClustersTab(settings)
        tab.set_persons(_persons(), {"person_16", "person_18"}, _events())
        labels = _labels(tab._match)
        assert labels == ["Anders Andersson (1870\u20131943)", "Anna Ek"]
        _pick(tab._match, "Anders Andersson (1870\u20131943)")
        assert settings.dna_match_person_id == "person_16"

    def test_dna_missing_person_kept(self):
        settings = DnaClusterSettings(dna_match_person_id="person_17")
        tab = DnaClustersTab(settings)
        tab.set_persons(_persons(), {"person_16"}, _events())
        assert tab._match.is_missing()
        assert settings.dna_match_person_id == "person_17"


class TestDialog:
    def test_set_project_data_feeds_events_and_sidebar_shows_years(self):
        data = ProjectData()
        data.persons = _persons()
        data.events = _events()
        data.dna_profiles = [
            DnaProfile(id="d1", person_id="person_16", company_id="c", test_type="autosomal")
        ]
        model = FilterModel()
        model.relationships.ancestor_filter.person_id = "person_16"
        dlg = FilterDialog()
        try:
            dlg.set_applied_model(model)
            dlg.set_project_data(data)
            rel = dlg._tabs["relationships"]
            assert "Anders Andersson (1870\u20131943)" in _labels(rel._ancestor.selector)
            assert _labels(dlg._tabs["dna_clusters"]._match) == [
                "Anders Andersson (1870\u20131943)"
            ]
            texts = dlg._sidebar.entry_texts()
            assert any(t.endswith(": Anders Andersson (1870\u20131943)") for t in texts)
            assert all(len(t) <= 100 and "person_" not in t for t in texts)
        finally:
            dlg.close()
