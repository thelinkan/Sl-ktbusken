"""Property and GUI tests for the filter dialog Sidebar (extend-filter task 9.2).

Covers Requirements 4.2, 4.3, 4.4, 4.12, 5.5, 5.8, 5.10, 25.7.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from hypothesis import given, settings
from PySide6.QtWidgets import QApplication, QScrollArea, QToolButton

from slaktbusken.model.filtering.event_condition import (
    MAXIMUM_EVENT_CONDITIONS,
    EventCondition,
)
from slaktbusken.model.filtering.filter_model import (
    MAX_DESCRIPTION_LENGTH,
    TAB_EVENTS_PLACES,
    TAB_GENERAL,
    TAB_RELATIONSHIPS,
    FilterModel,
)
from slaktbusken.ui import swedish_locale as sv
from slaktbusken.ui.dialogs.filter_dialog.sidebar import Sidebar, SidebarEntryLabel
from tests.test_model.filter_strategies import filter_models


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _entries(sb: Sidebar) -> list[SidebarEntryLabel]:
    return sb.findChildren(SidebarEntryLabel, "sidebarEntry")


def _removes(sb: Sidebar) -> list[QToolButton]:
    return sb.findChildren(QToolButton, "sidebarRemove")


def _heading(sb: Sidebar) -> str:
    return sb._heading.text()


def _capture(sb: Sidebar) -> dict:
    log = {"selected": [], "removed": 0, "cleared": 0}
    sb.condition_selected.connect(lambda t, h: log["selected"].append((t, h)))
    sb.condition_removed.connect(lambda: log.__setitem__("removed", log["removed"] + 1))
    sb.cleared_all.connect(lambda: log.__setitem__("cleared", log["cleared"] + 1))
    return log


# Feature: extend-filter, Property 6: Sidebar entries mirror Active_Conditions and stay within length
# **Validates: Requirements 4.2, 4.3, 4.4**
@settings(max_examples=100, deadline=None)
@given(model=filter_models())
def test_property_sidebar_entries_mirror_active_conditions(model):
    sb = Sidebar(model)
    texts = sb.entry_texts()
    assert len(texts) == model.total_count()
    assert _heading(sb) == f"Aktiva filter ({model.total_count()})"
    assert all(len(t) <= MAX_DESCRIPTION_LENGTH == 100 for t in texts)
    assert texts == [c.description for c in model.active_conditions()]
    if model.total_count() == 0:
        assert texts == []


@pytest.fixture
def model():
    return FilterModel()


class TestHeadingAndNote:
    def test_empty(self, model):
        sb = Sidebar(model)
        sb.show()
        assert _heading(sb) == "Aktiva filter (0)"
        assert sb.entry_texts() == []
        assert not sb._and_note.isVisible()

    def test_with_entries(self, model):
        model.general.given = "Erik"
        model.general.surname = "Svensson"
        sb = Sidebar(model)
        sb.show()
        assert _heading(sb) == "Aktiva filter (2)"
        assert len(sb.entry_texts()) == 2
        assert sb._and_note.isVisible()
        assert sb._and_note.text() == sv.FILTER_SIDEBAR_AND_NOTE

    def test_updates_within_one_refresh(self, model):
        sb = Sidebar(model)
        sb.show()
        model.general.given = "Erik"
        sb.refresh()
        assert _heading(sb) == "Aktiva filter (1)"
        assert sb._and_note.isVisible()
        model.general.given = ""
        sb.refresh()
        assert _heading(sb) == "Aktiva filter (0)"
        assert not sb._and_note.isVisible()


class TestRemoveAndClear:
    def test_remove_resets_refreshes_and_emits(self, model):
        model.general.given = "Erik"
        model.general.surname = "Svensson"
        sb = Sidebar(model)
        log = _capture(sb)
        _removes(sb)[0].click()
        assert model.general.given == ""
        assert model.general.surname == "Svensson"
        assert _heading(sb) == "Aktiva filter (1)"
        assert len(sb.entry_texts()) == 1
        assert log["removed"] == 1
        assert log["selected"] == []

    def test_clear_all_resets_everything(self, model):
        model.general.given = "Erik"
        model.events_places.place_id = "L1"
        model.events_places.add_condition()
        model.relationships.ancestor_filter.person_id = "I1"
        sb = Sidebar(model)
        log = _capture(sb)
        assert model.total_count() == 4
        sb._clear_all.click()
        assert model.total_count() == 0
        assert model.events_places.conditions == []
        assert sb.entry_texts() == []
        assert _heading(sb) == "Aktiva filter (0)"
        assert log["cleared"] == 1

    def test_clear_all_label(self, model):
        assert Sidebar(model)._clear_all.text() == sv.FILTER_SIDEBAR_CLEAR_ALL


class TestClick:
    def test_click_emits_tab_and_focus_hint(self, model):
        model.general.given = "Erik"
        model.relationships.ancestor_filter.person_id = "I1"
        sb = Sidebar(model)
        log = _capture(sb)
        conditions = model.active_conditions()
        _entries(sb)[1].click()
        assert log["selected"] == [(conditions[1].tab, conditions[1].focus_hint)]
        assert conditions[1].tab == TAB_RELATIONSHIPS
        assert log["removed"] == 0

    def test_stale_entry_click_does_not_emit(self, model):
        model.general.given = "Erik"
        model.general.surname = "Svensson"
        sb = Sidebar(model)
        log = _capture(sb)
        stale = _entries(sb)[0]
        model.general.given = ""  # condition disappears behind the sidebar's back
        snapshot = model.clone()
        stale.click()
        assert log["selected"] == []
        assert log["removed"] == 0
        assert model == snapshot
        assert _heading(sb) == "Aktiva filter (1)"

    def test_stale_remove_click_does_not_emit_or_change_state(self, model):
        model.general.given = "Erik"
        model.general.surname = "Svensson"
        sb = Sidebar(model)
        log = _capture(sb)
        stale = _removes(sb)[0]
        model.general.given = ""
        snapshot = model.clone()
        stale.click()
        assert log["removed"] == 0
        assert model == snapshot
        assert len(sb.entry_texts()) == 1


class TestNames:
    def test_resolved_names(self, model):
        model.events_places.place_id = "L1"
        model.relationships.ancestor_filter.person_id = "I1"
        names = {"L1": "Uppsala", "I1": "Anna Andersson"}
        sb = Sidebar(model, names.get)
        texts = sb.entry_texts()
        assert any(t.endswith(": Uppsala") for t in texts)
        assert any(t.endswith(": Anna Andersson") for t in texts)
        assert not any("L1" in t or "I1" in t for t in texts)

    def test_unresolved_ids(self, model):
        model.events_places.place_id = "L9"
        model.relationships.ancestor_filter.person_id = "I9"
        sb = Sidebar(model, lambda _id: None)
        texts = sb.entry_texts()
        assert any(t.endswith(sv.FILTER_MISSING_PLACE) for t in texts)
        assert any(t.endswith(sv.FILTER_MISSING_PERSON) for t in texts)
        assert sv.FILTER_MISSING_PLACE == "(okänd plats)"
        assert sv.FILTER_MISSING_PERSON == "(saknad person)"

    def test_long_resolved_name_stays_within_limit(self, model):
        model.events_places.place_id = "L1"
        sb = Sidebar(model, lambda _id: "x" * 300)
        assert all(len(t) <= 100 for t in sb.entry_texts())


class TestEventConditions:
    def test_event_condition_is_one_entry(self, model):
        model.events_places.conditions.append(EventCondition())
        sb = Sidebar(model)
        assert len(sb.entry_texts()) == 1
        assert len(_removes(sb)) == 1
        log = _capture(sb)
        _entries(sb)[0].click()
        assert log["selected"][0][0] == TAB_EVENTS_PLACES

    def test_remove_event_condition_removes_only_it(self, model):
        model.events_places.add_condition()
        model.events_places.add_condition()
        sb = Sidebar(model)
        _removes(sb)[0].click()
        assert len(model.events_places.conditions) == 1
        assert len(sb.entry_texts()) == 1


class TestScrollAndModelSwap:
    def test_entries_in_scroll_area(self, model):
        for _ in range(MAXIMUM_EVENT_CONDITIONS):
            model.events_places.add_condition()
        model.general.given = "Erik"
        sb = Sidebar(model)
        sb.resize(250, 200)
        sb.show()
        scroll = sb.findChild(QScrollArea)
        assert scroll is not None
        assert scroll.isAncestorOf(_entries(sb)[0])
        assert len(_entries(sb)) == MAXIMUM_EVENT_CONDITIONS + 1
        assert scroll.widget().sizeHint().height() > scroll.viewport().height()
        assert scroll.verticalScrollBar().maximum() > 0

    def test_set_model_swaps_and_refreshes(self, model):
        model.general.given = "Erik"
        sb = Sidebar(model)
        other = FilterModel()
        other.general.surname = "A"
        other.general.title = "B"
        sb.set_model(other)
        assert _heading(sb) == "Aktiva filter (2)"
        assert len(sb.entry_texts()) == 2
        # Further actions act on the new model, not the old one.
        _removes(sb)[0].click()
        assert other.total_count() == 1
        assert model.general.given == "Erik"
        assert sb.entry_texts()[0] != ""
        assert TAB_GENERAL == other.active_conditions()[0].tab


class TestWrapping:
    TITLE = (
        "ArkivDigital: Överståthållarämbetet, Skatteverket. Rotemännens arkiv. "
        "Rote 6 Dla:371 Stockholms stad Huvudstaden"
    )

    def _sidebar(self, model, title, width):
        model.events_places.source_id = "s1"
        sb = Sidebar(model)
        sb.set_source_resolver(lambda _sid: title)
        sb.refresh()
        sb.resize(width, 300)
        sb.show()
        QApplication.processEvents()
        return sb

    def _viewport_check(self, sb):
        scroll = sb.findChild(QScrollArea)
        viewport = scroll.viewport()
        assert not scroll.horizontalScrollBar().isVisible()
        for remove in _removes(sb):
            top_left = remove.mapTo(viewport, remove.rect().topLeft())
            bottom_right = remove.mapTo(viewport, remove.rect().bottomRight())
            assert top_left.x() >= 0 and top_left.y() >= 0
            assert bottom_right.x() < viewport.width()
        return scroll

    @pytest.mark.parametrize("width", [180, 600])
    def test_remove_button_visible_and_no_horizontal_scroll(self, model, width):
        sb = self._sidebar(model, self.TITLE, width)
        self._viewport_check(sb)
        sb.close()

    def test_long_title_wraps_to_several_lines_when_narrow(self, model):
        sb = self._sidebar(model, self.TITLE, 180)
        label = _entries(sb)[0]
        line = label.fontMetrics().lineSpacing()
        assert label.height() > line * 1.5
        sb.close()

    def test_long_word_without_spaces_wraps(self, model):
        sb = self._sidebar(model, "X" * 55, 180)
        label = _entries(sb)[0]
        assert label.height() > label.fontMetrics().lineSpacing() * 1.5
        self._viewport_check(sb)
        assert "\u200b" not in sb.entry_texts()[0]
        assert "\u200b" not in sb.entry_tooltips()[0]
        sb.close()

    def test_click_selects_and_remove_resets(self, model):
        sb = self._sidebar(model, self.TITLE, 180)
        log = _capture(sb)
        _entries(sb)[0].click()
        assert log["selected"] == [(TAB_EVENTS_PLACES, model.active_conditions()[0].focus_hint)]
        _removes(sb)[0].click()
        assert model.events_places.source_id is None
        assert log["removed"] == 1
        sb.close()

    def test_entry_is_keyboard_activatable(self, model):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        sb = self._sidebar(model, self.TITLE, 300)
        log = _capture(sb)
        label = _entries(sb)[0]
        assert label.focusPolicy() == Qt.FocusPolicy.StrongFocus
        QTest.keyClick(label, Qt.Key.Key_Return)
        QTest.keyClick(label, Qt.Key.Key_Space)
        QTest.mouseClick(label, Qt.MouseButton.LeftButton)
        assert len(log["selected"]) == 3
        sb.close()