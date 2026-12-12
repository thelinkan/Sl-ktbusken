"""GUI tests for GeneralTab (extend-filter task 8.6).

Covers Requirements 7.1, 7.7, 25.1.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QFormLayout, QLineEdit

from slaktbusken.model.filtering.filter_model import GENDER_ALL, GeneralSettings
from slaktbusken.ui import swedish_locale as sv
from slaktbusken.ui.dialogs.filter_dialog.general_tab import (
    LONG_TEXT_MAX_LENGTH,
    NAME_MAX_LENGTH,
    GeneralTab,
)

FIELDS = ("given", "surname", "birth_surname", "title", "occupation", "notes")


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def tab():
    settings = GeneralSettings()
    t = GeneralTab(settings)
    t.show()
    t.emitted = 0
    t.changed.connect(lambda: setattr(t, "emitted", t.emitted + 1))
    return t


def _edit(tab: GeneralTab, attr: str) -> QLineEdit:
    return tab._edits[attr]


class TestFieldsWriteToModel:
    @pytest.mark.parametrize("attr", FIELDS)
    def test_text_field_writes_to_model(self, tab, attr):
        _edit(tab, attr).textEdited.emit("abc")
        _edit(tab, attr).setText("abc")
        _edit(tab, attr).textEdited.emit("abc")
        assert getattr(tab._settings, attr) == "abc"
        assert tab.emitted >= 1

    def test_gender_writes_to_model(self, tab):
        tab._gender.setCurrentIndex(tab._gender.findData("F"))
        assert tab._settings.gender == "F"

    @pytest.mark.parametrize("attr", FIELDS)
    def test_whitespace_only_is_neutral(self, tab, attr):
        _edit(tab, attr).setText("   ")
        _edit(tab, attr).textEdited.emit("   ")
        assert tab._settings.active_conditions() == []

    def test_non_blank_text_is_active(self, tab):
        _edit(tab, "given").textEdited.emit("Erik")
        assert len(tab._settings.active_conditions()) == 1


class TestGender:
    def test_options_and_keys(self, tab):
        items = [
            (tab._gender.itemText(i), tab._gender.itemData(i))
            for i in range(tab._gender.count())
        ]
        assert items == [
            ("Alla", GENDER_ALL),
            ("Man", "M"),
            ("Kvinna", "F"),
            ("Annat", "X"),
            ("Okänt", "U"),
        ]

    @pytest.mark.parametrize("key", ["M", "F", "X", "U", GENDER_ALL])
    def test_each_option_maps_to_key(self, tab, key):
        tab._gender.setCurrentIndex(0 if key != "M" else 2)
        tab._gender.setCurrentIndex(tab._gender.findData(key))
        assert tab._settings.gender == key


class TestMaxLengths:
    @pytest.mark.parametrize("attr", ("given", "surname", "birth_surname"))
    def test_name_limit(self, tab, attr):
        assert _edit(tab, attr).maxLength() == NAME_MAX_LENGTH == 100

    @pytest.mark.parametrize("attr", ("title", "occupation", "notes"))
    def test_long_limit(self, tab, attr):
        assert _edit(tab, attr).maxLength() == LONG_TEXT_MAX_LENGTH == 500


class TestLoadAndSignals:
    def test_load_from_does_not_emit_and_shows_values(self, tab):
        s = GeneralSettings(given="Anna", notes="n", gender="X", title="Dr")
        tab.load_from(s)
        assert tab.emitted == 0
        assert _edit(tab, "given").text() == "Anna"
        assert _edit(tab, "notes").text() == "n"
        assert tab._gender.currentData() == "X"
        assert tab._settings is s

    def test_load_unknown_gender_falls_back_to_all(self, tab):
        tab.load_from(GeneralSettings(gender="zzz"))
        assert tab._gender.currentData() == GENDER_ALL

    def test_load_then_edit_writes_to_new_settings(self, tab):
        s = GeneralSettings()
        tab.load_from(s)
        _edit(tab, "title").textEdited.emit("Dr")
        assert s.title == "Dr"

    def test_user_edit_emits_changed(self, tab):
        _edit(tab, "surname").textEdited.emit("S")
        assert tab.emitted == 1
        tab._gender.setCurrentIndex(1)
        assert tab.emitted == 2


class TestFocus:
    @pytest.mark.parametrize("attr", FIELDS)
    def test_focus_text_field(self, tab, attr):
        tab.focus_field(f"general.{attr}")
        assert _edit(tab, attr).hasFocus()

    def test_focus_gender(self, tab):
        tab.focus_field("general.gender")
        assert tab._gender.hasFocus()

    def test_unknown_hint_does_nothing(self, tab):
        tab.focus_field("general.notes")
        tab.focus_field("general.nope")
        tab.focus_field("garbage")
        assert _edit(tab, "notes").hasFocus()


class TestLabels:
    def test_swedish_labels_in_order(self, tab):
        form = tab.layout()
        assert isinstance(form, QFormLayout)
        labels = [
            form.itemAt(r, QFormLayout.ItemRole.LabelRole).widget().text()
            for r in range(form.rowCount())
        ]
        assert labels == [
            "Förnamn", "Efternamn", "Födelseefternamn", "Kön",
            "Titel", "Yrke", "Anteckningar",
        ]
        assert labels[0] == sv.FILTER_FIELD_GIVEN

    def test_control_types(self, tab):
        assert isinstance(tab._gender, QComboBox)
        # design.md sketch shows Notes as a single-line field.
        assert type(_edit(tab, "notes")) is QLineEdit
