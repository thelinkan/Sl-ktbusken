"""GUI tests for FilterDialog.set_project_data (extend-filter task 10.4).

Covers Requirements 9.11, 17.15, 23.8.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from slaktbusken.model.dna import DnaCluster, DnaProfile
from slaktbusken.model.filtering.filter_model import FilterModel
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData
from slaktbusken.ui.dialogs.filter_dialog.filter_dialog import FilterDialog
from slaktbusken.ui.swedish_locale import FILTER_MISSING_PERSON, FILTER_MISSING_PLACE


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _person(pid: str, given: str, surname: str) -> Person:
    return Person(id=pid, sex="M", names=[Name(type="birth", given=given, surname=surname)])


def _data() -> ProjectData:
    data = ProjectData()
    data.persons = [_person("p1", "Anna", "Ek"), _person("p2", "Bo", "Berg")]
    data.places = [
        Place(id="pl1", type="country", name="Sverige"),
        Place(id="pl2", type="city", name="Ljusdal", parent_place_id="pl1"),
    ]
    data.dna_profiles = [
        DnaProfile(id="d1", person_id="p2", company_id="c1", test_type="autosomal")
    ]
    data.dna_clusters = [DnaCluster(id="k1", name="Klustret")]
    return data


def _model(**kw) -> FilterModel:
    model = FilterModel()
    model.events_places.place_id = kw.get("place")
    model.relationships.ancestor_filter.person_id = kw.get("ancestor")
    model.dna_clusters.dna_match_person_id = kw.get("match")
    return model


@pytest.fixture
def dlg():
    d = FilterDialog()
    d.show()
    QApplication.processEvents()
    yield d
    d.close()


def test_populates_selectors_places_and_clusters(dlg):
    dlg.set_project_data(_data())
    place_sel = dlg._tabs["events_places"]._place_filter
    texts = [place_sel.itemText(i) for i in range(place_sel.count())]
    assert "Ljusdal, Sverige" in texts
    ancestor = dlg._tabs["relationships"]._ancestor.selector
    assert {p.id for p in ancestor._offered_persons()} == {"p1", "p2"}
    model = dlg._tabs["dna_clusters"]._cluster_completer.model()
    assert model.stringList() == ["Klustret"]


def test_dna_selector_restricted_to_profile_persons(dlg):
    dlg.set_project_data(_data())
    match = dlg._tabs["dna_clusters"]._match
    assert [p.id for p in match._offered_persons()] == ["p2"]


def test_selected_ids_preserved_and_unresolved_indicated(dlg):
    dlg.set_applied_model(_model(place="gone", ancestor="nobody", match="p1"))
    dlg.set_project_data(_data())
    edited = dlg._pair.edited
    assert edited.events_places.place_id == "gone"
    assert edited.relationships.ancestor_filter.person_id == "nobody"
    # p1 exists but has no DnaProfile: unresolved among the DNA candidates.
    assert edited.dna_clusters.dna_match_person_id == "p1"
    place_sel = dlg._tabs["events_places"]._place_filter
    assert place_sel.selected_place_id() == "gone"
    assert place_sel.is_unresolved()
    assert place_sel.isEnabled()
    ancestor = dlg._tabs["relationships"]._ancestor.selector
    assert ancestor.missing_text() == FILTER_MISSING_PERSON
    assert ancestor.isEnabled()
    match = dlg._tabs["dna_clusters"]._match
    assert match.is_missing() and match.isEnabled()


def test_sidebar_shows_names_and_missing_texts(dlg):
    dlg.set_applied_model(_model(place="pl2", ancestor="p1", match="nobody"))
    dlg.set_project_data(_data())
    texts = "\n".join(dlg._sidebar.entry_texts())
    assert "Ljusdal, Sverige" in texts
    assert "Anna Ek" in texts
    assert FILTER_MISSING_PERSON in texts
    dlg.set_applied_model(_model(place="zzz"))
    dlg.set_project_data(_data())
    assert FILTER_MISSING_PLACE in "\n".join(dlg._sidebar.entry_texts())


def test_repeated_calls_and_empty_project(dlg):
    dlg.set_applied_model(_model(place="pl2", ancestor="p1"))
    dlg.set_project_data(_data())
    dlg.set_project_data(_data())
    assert dlg._pair.edited.events_places.place_id == "pl2"
    dlg.set_project_data(ProjectData())
    edited = dlg._pair.edited
    assert edited.events_places.place_id == "pl2"
    assert edited.relationships.ancestor_filter.person_id == "p1"
    texts = "\n".join(dlg._sidebar.entry_texts())
    assert FILTER_MISSING_PLACE in texts and FILTER_MISSING_PERSON in texts
    assert dlg._tabs["events_places"]._place_filter.isEnabled()
