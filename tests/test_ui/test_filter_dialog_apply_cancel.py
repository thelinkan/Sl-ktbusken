"""GUI tests for OK / Apply / Cancel of the filter dialog (extend-filter task 10.6).

Covers Requirements 6.1-6.7, 6.9, 6.15, 25.8.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtTest import QTest

from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import (
    TAB_EVENTS_PLACES,
    TAB_GENERAL,
    TABS,
    FilterModel,
)
from slaktbusken.ui.dialogs.filter_dialog.filter_dialog import FilterDialog
from slaktbusken.ui.swedish_locale import FILTER_ERROR_APPLY_FAILED


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def dlg():
    d = FilterDialog()
    d.show()
    QApplication.processEvents()
    yield d
    # Destroy the C++ dialog here, at a safe point. A dialog that Python keeps
    # alive (e.g. through a mock's call_args) would otherwise be destroyed by
    # the cyclic garbage collector at an arbitrary moment, possibly inside a
    # Qt call of a later test, which corrupts the heap (task 20.1).
    d.close()
    d.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def warn(monkeypatch):
    spy = MagicMock()
    monkeypatch.setattr(QMessageBox, "warning", spy)
    yield spy
    # The recorded calls hold the dialog (the parent argument).
    spy.reset_mock()


@pytest.fixture
def emitted(dlg):
    received: list[FilterModel] = []
    dlg.filter_applied.connect(received.append)
    return received


# -- helpers -----------------------------------------------------------------


def _type_given(dlg: FilterDialog, text: str) -> None:
    edit = dlg._tabs[TAB_GENERAL]._edits["given"]
    edit.clear()
    edit.setFocus()
    QTest.keyClicks(edit, text)


def _shown_given(dlg: FilterDialog) -> str:
    return dlg._tabs[TAB_GENERAL]._edits["given"].text()


def _edited_given(dlg: FilterDialog) -> str:
    return dlg._pair.edited.general.given


def _applied_given(dlg: FilterDialog) -> str:
    return dlg.applied_model().general.given


def _add_event_row(dlg: FilterDialog, date_from: str, date_to: str) -> None:
    tab = dlg._tabs[TAB_EVENTS_PLACES]
    tab._add_button.click()
    row = tab._rows[0]
    row.date_input._from_edit.setText(date_from)
    row.date_input._to_edit.setText(date_to)


def _sidebar_clear_all(dlg: FilterDialog) -> None:
    dlg._sidebar._clear_all.click()


# -- editing does not apply --------------------------------------------------


def test_editing_emits_nothing_and_keeps_applied(dlg, emitted):
    _type_given(dlg, "Erik")
    assert _edited_given(dlg) == "Erik"
    assert emitted == []
    assert _applied_given(dlg) == ""


def test_no_evaluation_while_editing(dlg, emitted, monkeypatch):
    spy = MagicMock(return_value=set())
    monkeypatch.setattr(FilterEvaluator, "evaluate", spy)
    _type_given(dlg, "Erik")
    _sidebar_clear_all(dlg)
    _type_given(dlg, "Anna")
    assert spy.call_count == 0
    assert emitted == []


# -- OK / Apply --------------------------------------------------------------


def test_ok_emits_once_with_clone_and_accepts(dlg, emitted):
    _type_given(dlg, "Erik")
    dlg._ok_button.click()
    assert len(emitted) == 1
    assert emitted[0].general.given == "Erik"
    assert dlg.result() == dlg.DialogCode.Accepted
    assert not dlg.isVisible()
    assert emitted[0] is not dlg._pair.applied
    assert emitted[0] is not dlg._pair.edited


def test_apply_emits_and_stays_open_without_shared_references(dlg, emitted):
    _type_given(dlg, "Erik")
    dlg._apply_button.click()
    assert len(emitted) == 1
    assert dlg.isVisible()
    assert _applied_given(dlg) == "Erik"
    assert _edited_given(dlg) == "Erik"
    assert dlg._pair.edited is not dlg._pair.applied
    # Mutating the emitted model must not change the dialog state.
    emitted[0].general.given = "Mutated"
    assert _applied_given(dlg) == "Erik"
    assert _edited_given(dlg) == "Erik"
    # Editing afterwards must not change the applied state.
    _type_given(dlg, "Anna")
    assert _applied_given(dlg) == "Erik"
    assert _edited_given(dlg) == "Anna"


# -- Cancel / reject ---------------------------------------------------------


def test_cancel_button_discards_edits_and_emits_nothing(dlg, emitted):
    _type_given(dlg, "Erik")
    dlg._cancel_button.click()
    assert emitted == []
    assert dlg.result() == dlg.DialogCode.Rejected
    assert _shown_given(dlg) == ""
    assert _edited_given(dlg) == ""


@pytest.mark.parametrize("how", ["close", "escape", "reject"])
def test_close_escape_and_reject_behave_like_cancel(dlg, emitted, how):
    _type_given(dlg, "Erik")
    if how == "close":
        dlg.close()
    elif how == "escape":
        QTest.keyClick(dlg, Qt.Key.Key_Escape)
    else:
        dlg.reject()
    QApplication.processEvents()
    assert emitted == []
    assert dlg.result() == dlg.DialogCode.Rejected
    assert not dlg.isVisible()
    assert _shown_given(dlg) == ""
    assert _edited_given(dlg) == ""
    assert _applied_given(dlg) == ""


def test_cancel_after_apply_restores_last_applied_state(dlg, emitted):
    """Requirement 6.9: apply A, apply B, edit C, Cancel shows B."""
    _type_given(dlg, "A")
    dlg._apply_button.click()
    _type_given(dlg, "B")
    dlg._apply_button.click()
    _type_given(dlg, "C")
    assert _edited_given(dlg) == "C"
    dlg._cancel_button.click()
    assert [m.general.given for m in emitted] == ["A", "B"]
    assert _shown_given(dlg) == "B"
    assert _edited_given(dlg) == "B"
    assert _applied_given(dlg) == "B"


def test_clear_all_only_changes_edited_until_applied(dlg, emitted):
    model = FilterModel()
    model.general.given = "Erik"
    dlg.set_applied_model(model)
    _sidebar_clear_all(dlg)
    assert _edited_given(dlg) == ""
    assert _shown_given(dlg) == ""
    assert _applied_given(dlg) == "Erik"
    assert emitted == []
    dlg._apply_button.click()
    assert len(emitted) == 1
    assert emitted[0].general.given == ""
    assert _applied_given(dlg) == ""


# -- validation --------------------------------------------------------------


@pytest.mark.parametrize("button", ["_ok_button", "_apply_button"])
@pytest.mark.parametrize(
    "date_from,date_to", [("1900", "1800"), ("inte ett datum", "")]
)
def test_invalid_dates_warn_stay_open_and_emit_nothing(
    dlg, emitted, warn, button, date_from, date_to
):
    _type_given(dlg, "Erik")
    _add_event_row(dlg, date_from, date_to)
    dlg._tab_widget.setCurrentIndex(0)
    edited_before = dlg._pair.edited.clone()
    getattr(dlg, button).click()
    assert warn.call_count == 1
    message = warn.call_args.args[2]
    assert message and ("datum" in message.lower())
    assert dlg.isVisible()
    assert dlg._tab_widget.currentIndex() == TABS.index(TAB_EVENTS_PLACES)
    assert emitted == []
    assert _applied_given(dlg) == ""
    assert dlg._pair.edited == edited_before
    assert dlg.result() != dlg.DialogCode.Accepted


# -- failing listener --------------------------------------------------------


@pytest.mark.parametrize("button", ["_ok_button", "_apply_button"])
def test_exception_in_listener_keeps_dialog_open_and_states_unchanged(
    dlg, warn, button
):
    def boom(_model):
        raise RuntimeError("listener failed")

    dlg.filter_applied.connect(boom)
    _type_given(dlg, "Erik")
    getattr(dlg, button).click()
    assert warn.call_count == 1
    assert warn.call_args.args[2] == FILTER_ERROR_APPLY_FAILED
    assert FILTER_ERROR_APPLY_FAILED == "Filtret kunde inte tillämpas."
    assert dlg.isVisible()
    assert _applied_given(dlg) == ""
    assert _edited_given(dlg) == "Erik"
    assert _shown_given(dlg) == "Erik"


# -- reopening ---------------------------------------------------------------


def test_set_applied_model_shows_state_in_all_tabs_and_sidebar(dlg):
    model = FilterModel()
    model.general.given = "Erik"
    model.relationships.children = "has"
    model.dna_clusters.cluster_name = "K1"
    model.research.cases = "has"
    model.events_places.add_condition()
    dlg.set_applied_model(model)
    assert _shown_given(dlg) == "Erik"
    assert len(dlg._tabs[TAB_EVENTS_PLACES]._rows) == 1
    assert dlg._pair.edited.tab_count(TABS[2]) >= 1
    titles = [dlg._tab_widget.tabText(i) for i in range(dlg._tab_widget.count())]
    assert all("(" in t for t in titles), titles
    from PySide6.QtWidgets import QPushButton
    from slaktbusken.ui.dialogs.filter_dialog.sidebar import SidebarEntryLabel
    entries = dlg._sidebar.findChildren(SidebarEntryLabel, "sidebarEntry")
    assert len(entries) == model.total_count()
    # The model passed in is not shared with the dialog.
    model.general.given = "Changed"
    assert _applied_given(dlg) == "Erik"
    assert _edited_given(dlg) == "Erik"
