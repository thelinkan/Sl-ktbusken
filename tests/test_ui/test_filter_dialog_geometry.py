"""GUI tests for Filter_Dialog geometry and splitter persistence (extend-filter task 10.7).

Covers Requirements 3.4, 3.5, 3.6, 3.7, 3.8, 25.7.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from slaktbusken.model.filtering.splitter_state import (
    DEFAULT_SPLITTER_SIZES,
    MIN_SIDEBAR_WIDTH,
    MIN_TAB_PANE_WIDTH,
    SPLITTER_SIZES_KEY,
)
from slaktbusken.ui.dialogs.filter_dialog.filter_dialog import FilterDialog
from slaktbusken.ui.window_geometry import WindowGeometryKeeper

TOLERANCE = 12
WIDE = (780, 520)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def geometry(qapp):
    """A WindowGeometryKeeper backed by a temp dict, as in the other dialog tests."""
    store: dict[str, str] = {}
    keeper = WindowGeometryKeeper(lambda: store)
    qapp.installEventFilter(keeper)
    yield store
    qapp.removeEventFilter(keeper)


@pytest.fixture
def state() -> dict[str, dict]:
    return {}


def _open(state, size=None, store=True) -> FilterDialog:
    dlg = FilterDialog(state_store=(lambda: state) if store else None)
    if size is not None:
        dlg.resize(*size)
    dlg.show()
    return dlg


def _close(dlg: FilterDialog, how: str) -> None:
    if how == "hide":
        dlg.hide()
    elif how == "cancel":
        dlg._cancel_button.click()
    elif how == "ok":
        dlg._ok_button.click()
    assert not dlg.isVisible()


def _near(actual, expected, tol=TOLERANCE) -> bool:
    return all(abs(a - e) <= tol for a, e in zip(actual, expected))


def test_geometry_restored_for_new_instance(geometry, state) -> None:
    first = _open(state, (760, 500))
    first.hide()
    assert "FilterDialog" in geometry
    second = _open(state)
    assert (second.width(), second.height()) == (760, 500)
    second.hide()


@pytest.mark.parametrize("how", ["hide", "cancel", "ok"])
def test_geometry_and_split_kept_however_closed(geometry, state, how) -> None:
    first = _open(state, WIDE)
    first._splitter.setSizes([500, 260])
    saved = first._splitter.sizes()
    _close(first, how)
    assert "FilterDialog" in geometry
    assert state["FilterDialog"][SPLITTER_SIZES_KEY] == saved
    second = _open(state)
    assert (second.width(), second.height()) == WIDE
    assert _near(second._splitter.sizes(), saved)
    second.hide()


def test_split_is_saved_on_every_hide(geometry, state) -> None:
    dlg = _open(state, WIDE)
    dlg._splitter.setSizes([540, 220])
    dlg.hide()
    first_saved = list(state["FilterDialog"][SPLITTER_SIZES_KEY])
    dlg.show()
    dlg._splitter.setSizes([400, 360])
    dlg.hide()
    assert state["FilterDialog"][SPLITTER_SIZES_KEY] != first_saved


def test_split_restored_only_on_first_show(geometry, state) -> None:
    dlg = _open(state, WIDE)
    dlg._splitter.setSizes([540, 220])
    dlg.hide()
    state["FilterDialog"] = {SPLITTER_SIZES_KEY: [400, 350]}
    dlg.show()  # same instance: keeps its own sizes
    assert dlg._splitter.sizes()[0] > 500  # not reset to the stored 400
    dlg.hide()


@pytest.mark.parametrize(
    "stored",
    [
        None,
        "nonsense",
        {},
        {SPLITTER_SIZES_KEY: "x"},
        {SPLITTER_SIZES_KEY: [500]},
        {SPLITTER_SIZES_KEY: ["a", "b"]},
        {SPLITTER_SIZES_KEY: [None, 3]},
        {SPLITTER_SIZES_KEY: [MIN_TAB_PANE_WIDTH - 1, 200]},
        {SPLITTER_SIZES_KEY: [500, MIN_SIDEBAR_WIDTH - 1]},
        {SPLITTER_SIZES_KEY: [-5, 400]},
    ],
)
def test_invalid_stored_values_give_default_split(geometry, stored) -> None:
    state: dict = {} if stored is None else {"FilterDialog": stored}
    ref_state: dict = {}
    reference = _open(ref_state, WIDE)
    expected = reference._splitter.sizes()
    reference.hide()
    dlg = _open(state, WIDE)
    sizes = dlg._splitter.sizes()
    assert _near(sizes, expected)
    # default ratio is kept (sidebar is narrower than the tab pane)
    assert sizes[0] > sizes[1]
    assert DEFAULT_SPLITTER_SIZES[0] > DEFAULT_SPLITTER_SIZES[1]
    dlg.hide()


def test_no_store_works(geometry) -> None:
    dlg = _open({}, WIDE, store=False)
    dlg._splitter.setSizes([600, 300])
    dlg.hide()
    dlg.show()
    dlg.hide()


def test_failing_store_does_not_raise(geometry) -> None:
    def broken():
        raise RuntimeError("boom")

    dlg = FilterDialog(state_store=broken)
    dlg.show()
    dlg.hide()
    dlg.show()
    dlg._ok_button.click()
    assert not dlg.isVisible()


def test_store_holds_only_splitter_sizes(geometry, state) -> None:
    dlg = _open(state, WIDE)
    dlg._tab_widget.setCurrentIndex(3)
    dlg.hide()
    assert set(state["FilterDialog"]) == {SPLITTER_SIZES_KEY}


def test_always_opens_on_general_tab(geometry, state) -> None:
    dlg = _open(state, WIDE)
    assert dlg._tab_widget.currentIndex() == 0
    dlg._tab_widget.setCurrentIndex(4)
    dlg.hide()
    again = _open(state)
    assert again._tab_widget.currentIndex() == 0
    again.hide()
    dlg.show()
    dlg.hide()


def test_split_is_adjustable_with_minimum_widths(geometry, state) -> None:
    dlg = _open(state, WIDE)
    dlg._splitter.setSizes([600, 150])
    wide_tabs = dlg._splitter.sizes()
    dlg._splitter.setSizes([400, 360])
    narrow_tabs = dlg._splitter.sizes()
    assert wide_tabs != narrow_tabs
    assert narrow_tabs[1] > wide_tabs[1]
    # extreme requests are clamped to the minimum widths
    dlg._splitter.setSizes([10, 700])
    assert dlg._splitter.sizes()[0] >= MIN_TAB_PANE_WIDTH
    dlg._splitter.setSizes([700, 10])
    assert dlg._splitter.sizes()[1] >= MIN_SIDEBAR_WIDTH
    assert dlg._tab_widget.minimumWidth() == MIN_TAB_PANE_WIDTH
    assert dlg._sidebar.minimumWidth() == MIN_SIDEBAR_WIDTH
    dlg.hide()


