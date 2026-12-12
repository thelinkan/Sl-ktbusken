"""GUI tests for the filter dialog widgets (extend-filter task 7.5).

Covers FilterDateInput, FilterPlaceSelector and FilterPersonSelector.

Covers Requirements 12.11, 12.12, 18.5, 23.7, 23.8, 25.11.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.ui import swedish_locale as sv
from slaktbusken.ui.dialogs.filter_dialog.widgets.date_input import FilterDateInput
from slaktbusken.ui.dialogs.filter_dialog.widgets.person_selector import (
    FilterPersonSelector,
)
from slaktbusken.ui.dialogs.filter_dialog.widgets.place_selector import (
    FilterPlaceSelector,
)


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


def _places() -> list[Place]:
    return [
        Place(id="pl1", name="Sverige", type="country"),
        Place(id="pl2", name="Ljusdal", type="city", parent_place_id="pl1"),
    ]


# ---------------------------------------------------------------------------
# FilterDateInput
# ---------------------------------------------------------------------------


class TestFilterDateInput:
    def test_empty_is_valid_and_neutral(self):
        w = FilterDateInput()
        assert w.from_text() is None and w.to_text() is None
        assert w.error_message("Födelse") is None

    def test_unreadable_from_message(self):
        w = FilterDateInput()
        w.set_dates("abc", None)
        assert w.error_message("Födelse") == sv.FILTER_ERROR_DATE_UNREADABLE.format(
            **{"fält": sv.FILTER_DATE_FROM}
        )

    def test_unreadable_to_message(self):
        w = FilterDateInput()
        w.set_dates("1900", "1900-13-45")
        assert w.error_message("Födelse") == sv.FILTER_ERROR_DATE_UNREADABLE.format(
            **{"fält": sv.FILTER_DATE_TO}
        )

    def test_from_after_to_message_names_condition(self):
        w = FilterDateInput()
        w.set_dates("1950", "1900")
        msg = w.error_message("Födelse")
        assert msg == sv.FILTER_ERROR_DATE_ORDER.format(**{"villkor": "Födelse"})
        assert "Från-datumet ligger efter till-datumet" in msg

    def test_unreadable_differs_from_order_message(self):
        w = FilterDateInput()
        w.set_dates("x", None)
        unreadable = w.error_message("V")
        w.set_dates("1950", "1900")
        assert unreadable != w.error_message("V")

    @pytest.mark.parametrize("value", ["1900", "1900-05", "1900-05-17"])
    def test_equal_dates_are_valid(self, value):
        w = FilterDateInput()
        w.set_dates(value, value)
        assert w.error_message("V") is None

    def test_texts_are_trimmed_and_changed_signal_emitted(self):
        w = FilterDateInput()
        seen: list[int] = []
        w.changed.connect(lambda: seen.append(1))
        w._from_edit.setText("  1900 ")
        assert w.from_text() == "1900"
        assert seen


# ---------------------------------------------------------------------------
# FilterPlaceSelector
# ---------------------------------------------------------------------------


class TestFilterPlaceSelector:
    def test_placeholder_is_default_and_no_place(self):
        w = FilterPlaceSelector(_places())
        assert w.currentText() == sv.FILTER_PLACE_PLACEHOLDER
        assert w.selected_place_id() is None
        assert w.selected_extra() is None
        assert not w.is_unresolved()

    def test_select_place_shows_hierarchy(self):
        w = FilterPlaceSelector(_places())
        w.set_selected_place_id("pl2")
        assert w.selected_place_id() == "pl2"
        assert w.currentText() == "Ljusdal, Sverige"

    def test_unresolved_id_is_kept_and_indicated(self):
        w = FilterPlaceSelector(_places())
        w.set_selected_place_id("gone")
        assert w.selected_place_id() == "gone"
        assert w.is_unresolved()
        assert w.currentText() == sv.FILTER_MISSING_PLACE == "(okänd plats)"

    def test_unresolved_id_survives_option_refresh(self):
        w = FilterPlaceSelector(_places())
        w.set_selected_place_id("gone")
        w.set_places(_places())
        assert w.selected_place_id() == "gone"
        assert w.is_unresolved()

    def test_selected_place_removed_becomes_unresolved(self):
        w = FilterPlaceSelector(_places())
        w.set_selected_place_id("pl2")
        w.set_places([Place(id="pl1", name="Sverige", type="country")])
        assert w.selected_place_id() == "pl2"
        assert w.is_unresolved()

    def test_unresolved_becomes_resolved_when_place_appears(self):
        w = FilterPlaceSelector([])
        w.set_selected_place_id("pl1")
        assert w.is_unresolved()
        w.set_places(_places())
        assert w.selected_place_id() == "pl1"
        assert not w.is_unresolved()

    def test_reselecting_placeholder_drops_unresolved_entry(self):
        w = FilterPlaceSelector(_places())
        w.set_selected_place_id("gone")
        w.set_selected_place_id(None)
        assert w.selected_place_id() is None
        assert w.currentText() == sv.FILTER_PLACE_PLACEHOLDER
        assert w.count() == 1 + len(_places())

    def test_extra_entries_never_reported_as_places(self):
        w = FilterPlaceSelector(_places(), extra_entries=[("has", "Har plats"), ("missing", "Saknar plats")])
        w.set_selected_extra("missing")
        assert w.selected_extra() == "missing"
        assert w.selected_place_id() is None
        w.set_selected_place_id("pl1")
        assert w.selected_place_id() == "pl1"
        assert w.selected_extra() is None

    def test_extra_entries_kept_when_places_refreshed(self):
        w = FilterPlaceSelector(_places(), extra_entries=[("has", "Har plats")])
        w.set_selected_extra("has")
        w.set_places(_places())
        assert w.selected_extra() == "has"
        assert w.selected_place_id() is None

    def test_without_extra_entries_only_places_offered(self):
        w = FilterPlaceSelector(_places())
        assert w.count() == 1 + len(_places())


# ---------------------------------------------------------------------------
# FilterPersonSelector
# ---------------------------------------------------------------------------


class TestFilterPersonSelector:
    def test_placeholder_and_no_selection(self):
        from PySide6.QtWidgets import QLineEdit

        w = FilterPersonSelector()
        w.set_persons(_persons())
        assert w.person_id() is None
        assert not w.is_missing()
        assert w.missing_text() == ""
        assert w.findChild(QLineEdit).placeholderText() == sv.FILTER_PERSON_PLACEHOLDER

    def test_set_resolved_person(self):
        w = FilterPersonSelector()
        w.set_persons(_persons())
        w.set_person_id("p2")
        assert w.person_id() == "p2"
        assert not w.is_missing()

    def test_unresolved_person_kept_and_indicated(self):
        w = FilterPersonSelector()
        w.set_persons(_persons())
        w.set_person_id("gone")
        assert w.person_id() == "gone"
        assert w.is_missing()
        assert w.missing_text() == sv.FILTER_MISSING_PERSON == "(saknad person)"
        assert not w._missing_label.isHidden()

    def test_unresolved_survives_refresh_and_resolves_later(self):
        w = FilterPersonSelector()
        w.set_persons([])
        w.set_person_id("p1")
        assert w.is_missing()
        w.set_persons(_persons())
        assert w.person_id() == "p1"
        assert not w.is_missing()
        assert w._missing_label.isHidden()

    def test_candidate_restriction_limits_offered_persons(self):
        w = FilterPersonSelector(candidate_ids={"p1", "p3"})
        w.set_persons(_persons())
        assert {p.id for p in w._offered_persons()} == {"p1", "p3"}

    def test_person_outside_candidates_is_missing_but_kept(self):
        w = FilterPersonSelector(candidate_ids={"p1"})
        w.set_persons(_persons())
        w.set_person_id("p2")
        assert w.person_id() == "p2"
        assert w.is_missing()

    def test_set_candidate_ids_and_remove_restriction(self):
        w = FilterPersonSelector()
        w.set_persons(_persons())
        w.set_candidate_ids({"p2"})
        assert [p.id for p in w._offered_persons()] == ["p2"]
        w.set_candidate_ids(None)
        assert len(w._offered_persons()) == 3

    def test_empty_candidates_offer_nobody(self):
        w = FilterPersonSelector(candidate_ids=[])
        w.set_persons(_persons())
        assert w._offered_persons() == []

    def test_signal_on_user_selection_and_clear(self):
        w = FilterPersonSelector()
        w.set_persons(_persons())
        seen: list = []
        w.person_changed.connect(seen.append)
        w._on_person_selected("p3")
        assert w.person_id() == "p3" and seen == ["p3"]
        w._on_person_cleared()
        assert w.person_id() is None and seen == ["p3", None]

    def test_clear_resets_stored_id(self):
        w = FilterPersonSelector()
        w.set_persons(_persons())
        w.set_person_id("gone")
        w.clear()
        assert w.person_id() is None
        assert not w.is_missing()

