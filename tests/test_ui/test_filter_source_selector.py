"""GUI tests for the filter source selector and its Sidebar entry (task 21.2).

Covers Requirements 26.1, 26.4, 26.5 and the Sidebar tooltip (4.4, 26.7, 26.8).
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton
from slaktbusken.ui.dialogs.filter_dialog.sidebar import SidebarEntryLabel

from slaktbusken.model.filtering.filter_model import (
    MAX_DESCRIPTION_LENGTH,
    EventsPlacesSettings,
    FilterModel,
)
from slaktbusken.model.project import ProjectData
from slaktbusken.model.source import Source
from slaktbusken.ui.dialogs.filter_dialog.events_places_tab import EventsPlacesTab
from slaktbusken.ui.dialogs.filter_dialog.filter_dialog import FilterDialog
from slaktbusken.ui.dialogs.filter_dialog.sidebar import Sidebar
from slaktbusken.ui.dialogs.filter_dialog.widgets.source_selector import (
    FilterSourceSelector,
)
from slaktbusken.ui.swedish_locale import (
    FILTER_MISSING_SOURCE,
    FILTER_SOURCE_PLACEHOLDER,
)


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _source(sid: str, title: str) -> Source:
    return Source(id=sid, provider="", source_type="", title=title)


def _sources() -> list[Source]:
    return [_source("s1", "kyrkbok"), _source("s2", "Älvdalens bouppteckning"),
            _source("s3", "Husförhör")]


def _texts(sel: FilterSourceSelector) -> list[str]:
    return [sel.itemText(i) for i in range(sel.count())]


def _data(sources) -> ProjectData:
    data = ProjectData()
    data.sources = list(sources)
    return data


LONG_TITLE = "Mycket lång källtitel " * 8  # well over 60 characters


# -- selector ---------------------------------------------------------------

def test_placeholder_and_no_selection_by_default():
    sel = FilterSourceSelector(_sources())
    assert sel.itemText(0) == FILTER_SOURCE_PLACEHOLDER == "— Välj källa —"
    assert sel.selected_source_id() is None
    assert sel.currentIndex() == 0


def test_sorted_by_title_case_insensitive():
    sel = FilterSourceSelector(_sources())
    assert _texts(sel)[1:] == ["Husförhör", "kyrkbok", "Älvdalens bouppteckning"]


def test_item_tooltip_is_full_title_and_popup_wide():
    sel = FilterSourceSelector([_source("s1", LONG_TITLE)])
    assert sel.itemData(1, Qt.ItemDataRole.ToolTipRole) == LONG_TITLE
    assert sel.view().minimumWidth() >= sel.fontMetrics().horizontalAdvance(LONG_TITLE) \
        or sel.view().minimumWidth() == 800


def test_unresolved_id_is_kept():
    sel = FilterSourceSelector(_sources())
    sel.set_selected_source_id("gone")
    assert sel.selected_source_id() == "gone"
    assert sel.is_unresolved()
    assert sel.currentText() == FILTER_MISSING_SOURCE == "(okänd källa)"
    sel.set_sources(_sources())
    assert sel.selected_source_id() == "gone"
    sel.set_selected_source_id("s1")
    assert not sel.is_unresolved()
    assert FILTER_MISSING_SOURCE not in _texts(sel)


def test_set_sources_keeps_selected_id_and_resolves_it():
    sel = FilterSourceSelector()
    sel.set_selected_source_id("s2")
    assert sel.is_unresolved()
    sel.set_sources(_sources())
    assert sel.selected_source_id() == "s2"
    assert not sel.is_unresolved()
    assert sel.currentText() == "Älvdalens bouppteckning"


# -- tab --------------------------------------------------------------------

def test_tab_writes_model_and_emits_changed():
    settings = EventsPlacesSettings()
    tab = EventsPlacesTab(settings)
    tab.set_sources(_sources())
    emitted: list[bool] = []
    tab.changed.connect(lambda: emitted.append(True))
    tab._source_filter.setCurrentIndex(tab._source_filter.findData("s3"))
    assert settings.source_id == "s3"
    assert emitted == [True]
    tab._source_filter.setCurrentIndex(0)
    assert settings.source_id is None
    assert len(emitted) == 2


def test_tab_load_from_and_set_sources_do_not_emit():
    settings = EventsPlacesSettings(source_id="s1")
    tab = EventsPlacesTab(EventsPlacesSettings())
    emitted: list[bool] = []
    tab.changed.connect(lambda: emitted.append(True))
    tab.load_from(settings)
    assert tab._source_filter.selected_source_id() == "s1"
    tab.set_sources(_sources())
    assert tab._source_filter.selected_source_id() == "s1"
    assert settings.source_id == "s1"
    assert emitted == []


def test_tab_focus_field_source():
    tab = EventsPlacesTab(EventsPlacesSettings())
    tab.show()
    QApplication.processEvents()
    tab.focus_field("events_places.source")
    QApplication.processEvents()
    assert tab._source_filter.hasFocus() or tab._source_filter.lineEdit().hasFocus()
    tab.close()


# -- dialog / sidebar -------------------------------------------------------

@pytest.fixture
def dlg():
    d = FilterDialog()
    d.show()
    QApplication.processEvents()
    yield d
    d.close()


def _entries(d: FilterDialog) -> list[SidebarEntryLabel]:
    return d._sidebar.findChildren(SidebarEntryLabel, "sidebarEntry")


def test_set_project_data_populates_sources(dlg):
    dlg.set_project_data(_data(_sources()))
    sel = dlg._tabs["events_places"]._source_filter
    assert _texts(sel)[1:] == ["Husförhör", "kyrkbok", "Älvdalens bouppteckning"]


def test_set_project_data_keeps_selected_id(dlg):
    dlg._pair.edited.events_places.source_id = "s1"
    dlg._tabs["events_places"].load_from(dlg._pair.edited.events_places)
    dlg.set_project_data(_data([]))
    assert dlg._pair.edited.events_places.source_id == "s1"
    assert dlg._tabs["events_places"]._source_filter.is_unresolved()
    dlg.set_project_data(_data(_sources()))
    assert dlg._pair.edited.events_places.source_id == "s1"
    assert not dlg._tabs["events_places"]._source_filter.is_unresolved()


def test_sidebar_short_title_text_and_tooltip(dlg):
    dlg.set_project_data(_data(_sources()))
    dlg._pair.edited.events_places.source_id = "s3"
    dlg._sidebar.refresh()
    assert dlg._sidebar.entry_texts() == ["Källa: Husförhör"]
    assert dlg._sidebar.entry_tooltips() == ["Källa: Husförhör"]


def test_sidebar_truncates_long_title_with_full_tooltip(dlg):
    dlg.set_project_data(_data([_source("s1", LONG_TITLE)]))
    dlg._pair.edited.events_places.source_id = "s1"
    dlg._sidebar.refresh()
    text = dlg._sidebar.entry_texts()[0]
    assert text == "Källa: " + LONG_TITLE[:60] + "…"
    assert len(text) <= MAX_DESCRIPTION_LENGTH
    assert LONG_TITLE in dlg._sidebar.entry_tooltips()[0]


def test_sidebar_unknown_source_text(dlg):
    dlg.set_project_data(_data(_sources()))
    dlg._pair.edited.events_places.source_id = "nope"
    dlg._sidebar.refresh()
    assert dlg._sidebar.entry_texts() == ["Källa: (okänd källa)"]


def test_sidebar_uses_condition_tooltip_without_resolver():
    model = FilterModel()
    model.events_places.source_id = "s1"
    sb = Sidebar(model)
    assert sb.entry_texts() == ["Källa: s1"]
    assert sb.entry_tooltips() == ["Källa: s1"]


def test_sidebar_remove_resets_selector(dlg):
    dlg.set_project_data(_data(_sources()))
    sel = dlg._tabs["events_places"]._source_filter
    sel.setCurrentIndex(sel.findData("s1"))
    assert dlg._pair.edited.events_places.source_id == "s1"
    assert len(_entries(dlg)) == 1
    dlg._sidebar.findChildren(QToolButton, "sidebarRemove")[0].click()
    assert dlg._pair.edited.events_places.source_id is None
    assert sel.selected_source_id() is None
    assert sel.currentIndex() == 0


def test_sidebar_entry_click_opens_events_places_tab(dlg):
    dlg.set_project_data(_data(_sources()))
    dlg._pair.edited.events_places.source_id = "s1"
    dlg._sidebar.refresh()
    dlg._tab_widget.setCurrentIndex(0)
    _entries(dlg)[0].click()
    assert dlg._tab_widget.currentIndex() == 1
