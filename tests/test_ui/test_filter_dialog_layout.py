"""GUI tests for the filter dialog layout and Sidebar interaction (extend-filter task 10.5).

Covers Requirements 2.1, 2.11, 3.2, 3.3, 3.12, 5.1, 5.10, 25.7.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QPushButton,
    QScrollArea,
    QSplitter,
    QToolButton,
    QWidget,
)

from slaktbusken.model.filtering.event_condition import EventCondition
from slaktbusken.model.filtering.filter_model import TABS, FilterModel
from slaktbusken.model.filtering.filter_state import FilterStatePair
from slaktbusken.ui.dialogs.filter_dialog.filter_dialog import FilterDialog
from slaktbusken.ui.dialogs.filter_dialog.sidebar import SidebarEntryLabel

TAB_LABELS = [
    "Allmänt",
    "Händelser och platser",
    "Släktskap",
    "DNA och Kluster",
    "Forskningsärenden",
]


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _tab_titles(dlg: FilterDialog) -> list[str]:
    tw = dlg._tab_widget
    return [tw.tabText(i) for i in range(tw.count())]


def _entries(dlg: FilterDialog) -> list[SidebarEntryLabel]:
    return dlg._sidebar.findChildren(SidebarEntryLabel, "sidebarEntry")


def _removes(dlg: FilterDialog) -> list[QToolButton]:
    return dlg._sidebar.findChildren(QToolButton, "sidebarRemove")


def _has_focus(dlg: FilterDialog, widget: QWidget) -> bool:
    focused = dlg.focusWidget()
    return focused is not None and (focused is widget or widget.isAncestorOf(focused))


def _full_model() -> FilterModel:
    model = FilterModel()
    model.general.given = "Erik"
    model.events_places.conditions.append(EventCondition())
    model.relationships.children = "has"
    model.dna_clusters.cluster_name = "K1"
    model.research.cases = "has"
    return model


@pytest.fixture
def dlg():
    d = FilterDialog()
    d.show()
    QApplication.processEvents()
    yield d
    d.close()


@pytest.fixture
def full_dlg():
    d = FilterDialog(pair=FilterStatePair(_full_model()))
    d.show()
    QApplication.processEvents()
    yield d
    d.close()


def _type_given(dlg: FilterDialog, text: str) -> None:
    edit = dlg._tabs["general"]._edits["given"]
    edit.setText(text)
    edit.textEdited.emit(text)


class TestLayout:
    def test_five_tabs_in_order(self, dlg):
        assert dlg._tab_widget.count() == 5
        assert _tab_titles(dlg) == TAB_LABELS
        assert list(TABS) == [
            "general", "events_places", "relationships", "dna_clusters", "research",
        ]

    def test_opens_on_general_tab(self, dlg):
        assert dlg._tab_widget.currentIndex() == 0

    def test_sidebar_right_of_tabs_in_splitter(self, dlg):
        assert isinstance(dlg._splitter, QSplitter)
        assert dlg._splitter.count() == 2
        assert dlg._splitter.widget(0) is dlg._tab_widget
        assert dlg._splitter.widget(1) is dlg._sidebar
        assert not dlg._tab_widget.isAncestorOf(dlg._sidebar)
        assert dlg._sidebar.x() >= dlg._tab_widget.x() + dlg._tab_widget.width()

    def test_tab_content_is_scrollable(self, dlg):
        for i in range(dlg._tab_widget.count()):
            scroll = dlg._tab_widget.widget(i)
            assert isinstance(scroll, QScrollArea)
            assert scroll.widget() is dlg._tabs[TABS[i]]

    def test_sidebar_scrolls_independently(self, dlg):
        areas = dlg._sidebar.findChildren(QScrollArea)
        assert areas
        assert not any(dlg._tab_widget.isAncestorOf(a) for a in areas)

    def test_size_constant_across_tab_switches(self, dlg):
        size = dlg.size()
        for i in list(range(5)) + [0]:
            dlg._tab_widget.setCurrentIndex(i)
            QApplication.processEvents()
            assert dlg.size() == size

    def test_minimum_size(self, dlg):
        assert dlg.minimumSize() == QSize(640, 480)

    def test_movable_and_resizable(self, dlg):
        assert dlg.minimumSize() != dlg.maximumSize()
        dlg.resize(900, 700)
        assert dlg.size() == QSize(900, 700)
        assert not (dlg.windowFlags() & Qt.WindowType.MSWindowsFixedSizeDialogHint)

    def test_buttons_swedish(self, dlg):
        texts = {b.text() for b in dlg.findChildren(QPushButton)}
        assert {"Avbryt", "Verkställ", "OK"} <= texts
        assert dlg._cancel_button.text() == "Avbryt"
        assert dlg._apply_button.text() == "Verkställ"
        assert dlg._ok_button.text() == "OK"

    def test_sidebar_labels_swedish(self, dlg):
        assert dlg._sidebar._heading.text() == "Aktiva filter (0)"
        assert dlg._sidebar._clear_all.text() == "Rensa alla filter"


class TestTabCounts:
    def test_no_count_without_conditions(self, dlg):
        assert _tab_titles(dlg) == TAB_LABELS

    def test_count_shown_only_for_active_tabs(self, full_dlg):
        assert _tab_titles(full_dlg) == [f"{label} (1)" for label in TAB_LABELS]

    def test_count_updates_on_change_for_tab_not_shown(self, dlg):
        dlg._tabs["events_places"]._add_button.click()
        assert dlg._tab_widget.currentIndex() == 0
        assert dlg._tab_widget.tabText(1) == "Händelser och platser (1)"
        assert dlg._tab_widget.tabText(0) == "Allmänt"

    def test_count_two_and_back(self, dlg):
        _type_given(dlg, "Erik")
        dlg._tabs["general"]._edits["surname"].setText("Svensson")
        dlg._tabs["general"]._edits["surname"].textEdited.emit("Svensson")
        assert dlg._tab_widget.tabText(0) == "Allmänt (2)"
        _type_given(dlg, "")
        assert dlg._tab_widget.tabText(0) == "Allmänt (1)"
        dlg._tabs["general"]._edits["surname"].setText("")
        dlg._tabs["general"]._edits["surname"].textEdited.emit("")
        assert dlg._tab_widget.tabText(0) == "Allmänt"

    def test_sidebar_heading_counts(self, dlg):
        _type_given(dlg, "Erik")
        assert dlg._sidebar._heading.text() == "Aktiva filter (1)"
        dlg._tabs["events_places"]._add_button.click()
        assert dlg._sidebar._heading.text() == "Aktiva filter (2)"

    def test_settings_kept_when_switching_tabs(self, dlg):
        _type_given(dlg, "Erik")
        for i in (1, 2, 3, 4, 0):
            dlg._tab_widget.setCurrentIndex(i)
        assert dlg._tabs["general"]._edits["given"].text() == "Erik"
        assert dlg._tab_widget.tabText(0) == "Allmänt (1)"


class TestSidebarInteraction:
    def _focus_targets(self, dlg):
        return [
            dlg._tabs["general"]._edits["given"],
            None,  # first Event_Condition row, resolved below
            dlg._tabs["relationships"]._combos["children"],
            dlg._tabs["dna_clusters"]._cluster,
            dlg._tabs["research"]._combos["cases"],
        ]

    @pytest.mark.parametrize("index", range(5))
    def test_click_shows_tab_and_focuses_field(self, full_dlg, index):
        dlg = full_dlg
        entries = _entries(dlg)
        assert len(entries) == 5
        other = (index + 1) % 5
        dlg._tab_widget.setCurrentIndex(other)
        entries[index].click()  # synchronous: well within 200 ms
        assert dlg._tab_widget.currentIndex() == index
        target = self._focus_targets(dlg)[index]
        if target is None:
            target = dlg._tabs["events_places"]._rows[0]
        assert _has_focus(dlg, target)

    def test_remove_resets_controls_and_counts(self, full_dlg):
        dlg = full_dlg
        _removes(dlg)[0].click()
        assert dlg._tabs["general"]._edits["given"].text() == ""
        assert dlg._tab_widget.tabText(0) == "Allmänt"
        assert dlg._tab_widget.tabText(1) == "Händelser och platser (1)"
        assert dlg._sidebar._heading.text() == "Aktiva filter (4)"
        assert dlg._pair.edited.general.given == ""

    def test_remove_event_condition_removes_row(self, full_dlg):
        dlg = full_dlg
        _removes(dlg)[1].click()
        assert dlg._tabs["events_places"]._rows == []
        assert dlg._tab_widget.tabText(1) == "Händelser och platser"

    def test_remove_dna_and_research_reset_controls(self, full_dlg):
        dlg = full_dlg
        _removes(dlg)[4].click()
        assert dlg._tabs["research"]._combos["cases"].currentData() == "all"
        _removes(dlg)[3].click()
        assert dlg._tabs["dna_clusters"]._cluster.text() == ""
        assert dlg._tab_widget.tabText(3) == "DNA och Kluster"
        assert dlg._tab_widget.tabText(4) == "Forskningsärenden"

    def test_clear_all_resets_every_tab(self, full_dlg):
        dlg = full_dlg
        dlg._sidebar._clear_all.click()
        assert dlg._tabs["general"]._edits["given"].text() == ""
        assert dlg._tabs["events_places"]._rows == []
        assert dlg._tabs["relationships"]._combos["children"].currentData() == "all"
        assert dlg._tabs["dna_clusters"]._cluster.text() == ""
        assert dlg._tabs["research"]._combos["cases"].currentData() == "all"
        assert _tab_titles(dlg) == TAB_LABELS
        assert dlg._sidebar._heading.text() == "Aktiva filter (0)"
        assert _entries(dlg) == []

    def test_stale_entry_removed_without_tab_change(self, dlg):
        _type_given(dlg, "Erik")
        stale = _entries(dlg)[0]
        dlg._pair.edited.general.given = ""  # condition vanishes behind the Sidebar
        dlg._tab_widget.setCurrentIndex(2)
        stale.click()
        assert dlg._tab_widget.currentIndex() == 2
        assert dlg._sidebar.entry_texts() == []
        assert dlg._sidebar._heading.text() == "Aktiva filter (0)"
