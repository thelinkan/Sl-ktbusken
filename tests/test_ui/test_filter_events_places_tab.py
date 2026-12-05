"""GUI tests for EventsPlacesTab (extend-filter task 8.7).

Covers Requirements 10.1, 10.2, 10.5, 10.6, 10.7, 13.1, 15.1, 15.13, 25.7.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QScrollArea

from slaktbusken.model.filtering.event_condition import (
    EVENT_TYPE_ALL,
    MAXIMUM_EVENT_CONDITIONS,
    EventCondition,
)
from slaktbusken.model.filtering.filter_model import EventsPlacesSettings
from slaktbusken.model.place import Place
from slaktbusken.ui import swedish_locale as sv
from slaktbusken.ui.dialogs.filter_dialog.events_places_tab import EventsPlacesTab
from slaktbusken.ui.dialogs.filter_dialog.widgets.place_selector import (
    PLACEHOLDER_TEXT,
    UNRESOLVED_TEXT,
)


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _places() -> list[Place]:
    return [
        Place(id="pl1", type="city", name="Ljusdal"),
        Place(id="pl2", type="city", name="Arvika"),
    ]


def _count(tab):
    tab.emitted = 0
    tab.changed.connect(lambda: setattr(tab, "emitted", tab.emitted + 1))
    return tab


def _make(settings=None):
    settings = settings if settings is not None else EventsPlacesSettings()
    tab = EventsPlacesTab(settings)
    tab.show()
    tab.set_places(_places())
    return _count(tab), settings


@pytest.fixture
def env():
    return _make()


def _set_data(combo, key):
    combo.setCurrentIndex(combo.findData(key))


def test_add_button_adds_row_and_condition(env):
    tab, settings = env
    tab._add_button.click()
    assert len(settings.conditions) == 1
    assert len(tab._rows) == 1
    assert tab.emitted == 1
    assert settings.conditions[0] == EventCondition()


def test_remove_keeps_other_rows_values(env):
    tab, settings = env
    for _ in range(3):
        tab._add_button.click()
    for i, row in enumerate(tab._rows):
        row.cause_text.setText(f"t{i}")
    tab.emitted = 0
    tab._rows[1].remove_button.click()
    assert [c.cause_of_death_text for c in settings.conditions] == ["t0", "t2"]
    assert [r.cause_text.text() for r in tab._rows] == ["t0", "t2"]
    assert tab.emitted == 1


def test_row_edit_updates_model_and_emits(env):
    tab, settings = env
    tab._add_button.click()
    tab.emitted = 0
    _set_data(tab._rows[0].condition_type, "missing")
    assert settings.conditions[0].condition_type == "missing"
    assert tab.emitted >= 1


def test_cap_disables_add_button_with_tooltip(env):
    tab, settings = env
    for _ in range(MAXIMUM_EVENT_CONDITIONS):
        assert tab._add_button.isEnabled()
        tab._add_button.click()
    assert len(settings.conditions) == MAXIMUM_EVENT_CONDITIONS
    assert not tab._add_button.isEnabled()
    assert tab._add_button.toolTip() == "Högst 20 händelsevillkor kan läggas till."
    tab._rows[0].remove_button.click()
    assert tab._add_button.isEnabled()
    assert tab._add_button.toolTip() == ""


def test_field_visibility_per_condition_and_event_type(env):
    tab, _ = env
    tab._add_button.click()
    QApplication.processEvents()  # queued show of the new row
    row = tab._rows[0]
    assert row.date_input.isVisible() and row.place.isVisible() and row.source.isVisible()
    assert not row.cause_option.isVisible()
    assert not row.cause_text.isVisible()

    _set_data(row.event_type, "death")
    assert row.cause_option.isVisible()
    assert not row.cause_text.isVisible()

    _set_data(row.cause_option, "specific")
    assert row.cause_text.isVisible()

    _set_data(row.condition_type, "missing")
    for w in (row.date_input, row.place, row.source, row.cause_option, row.cause_text):
        assert not w.isVisible()

    _set_data(row.condition_type, "multiple")
    assert not row.date_input.isVisible()
    assert not row.cause_option.isVisible()


def test_hidden_values_retained_in_model(env):
    tab, settings = env
    tab._add_button.click()
    row = tab._rows[0]
    row.date_input._from_edit.setText("1900")
    row.cause_text.setText("hjärta")
    _set_data(row.source, "has")
    _set_data(row.condition_type, "missing")
    c = settings.conditions[0]
    assert c.date_from == "1900"
    assert c.cause_of_death_text == "hjärta"
    assert c.source_option == "has"
    _set_data(row.condition_type, "has")
    assert row.date_input.from_text() == "1900"


def test_place_option_mapping_in_row(env):
    tab, settings = env
    tab._add_button.click()
    row = tab._rows[0]
    assert settings.conditions[0].place_option == "empty"
    row.place.set_selected_extra("has")
    row.place.currentIndexChanged.emit(row.place.currentIndex())
    assert settings.conditions[0].place_option == "has"
    assert settings.conditions[0].place_id is None
    row.place.set_selected_extra("missing")
    row.place.currentIndexChanged.emit(row.place.currentIndex())
    assert settings.conditions[0].place_option == "missing"
    row.place.set_selected_place_id("pl2")
    row.place.currentIndexChanged.emit(row.place.currentIndex())
    assert settings.conditions[0].place_option == "specific"
    assert settings.conditions[0].place_id == "pl2"
    row.place.set_selected_place_id(None)
    row.place.currentIndexChanged.emit(row.place.currentIndex())
    assert settings.conditions[0].place_option == "empty"
    assert row.place.currentText() == PLACEHOLDER_TEXT


def test_row_place_labels_and_load():
    settings = EventsPlacesSettings(
        conditions=[
            EventCondition(place_option="has"),
            EventCondition(place_option="missing"),
            EventCondition(place_option="specific", place_id="pl1"),
        ]
    )
    tab, _ = _make(settings)
    assert [r.place.currentText() for r in tab._rows] == [
        "Har plats",
        "Saknar plats",
        "Ljusdal",
    ]
    assert tab._rows[2].place.selected_place_id() == "pl1"


def test_unresolved_place_in_filter_and_rows():
    settings = EventsPlacesSettings(
        place_id="gone",
        conditions=[EventCondition(place_option="specific", place_id="gone")],
    )
    tab, _ = _make(settings)
    assert tab._place_filter.currentText() == UNRESOLVED_TEXT
    assert tab._place_filter.selected_place_id() == "gone"
    row = tab._rows[0]
    assert row.place.currentText() == UNRESOLVED_TEXT
    assert row.place.is_unresolved()
    assert row.to_condition().place_id == "gone"
    assert settings.place_id == "gone"


def test_place_filter_change_updates_settings(env):
    tab, settings = env
    tab._place_filter.set_selected_place_id("pl1")
    assert settings.place_id == "pl1"
    assert tab.emitted >= 1


def test_validate_order_names_condition(env):
    tab, _ = env
    tab._add_button.click()
    tab._add_button.click()
    row = tab._rows[1]
    row.date_input._from_edit.setText("1950")
    row.date_input._to_edit.setText("1900")
    msg = tab.validate()
    assert msg == sv.FILTER_ERROR_DATE_ORDER.format(
        **{"villkor": f"{sv.FILTER_EVENT_CONDITIONS_HEADING} 2"}
    )


def test_validate_unreadable_names_field(env):
    tab, _ = env
    tab._add_button.click()
    row = tab._rows[0]
    row.date_input._to_edit.setText("inte ett datum")
    assert tab.validate() == sv.FILTER_ERROR_DATE_UNREADABLE.format(
        **{"fält": sv.FILTER_DATE_TO}
    )
    row.date_input._to_edit.setText("")
    row.date_input._from_edit.setText("inte ett datum")
    assert tab.validate() == sv.FILTER_ERROR_DATE_UNREADABLE.format(
        **{"fält": sv.FILTER_DATE_FROM}
    )
    row.date_input._from_edit.setText("1900")
    assert tab.validate() is None


def test_validate_skips_hidden_date_fields(env):
    tab, _ = env
    tab._add_button.click()
    row = tab._rows[0]
    row.date_input._from_edit.setText("1950")
    row.date_input._to_edit.setText("1900")
    assert tab.validate() is not None
    _set_data(row.condition_type, "missing")
    assert tab.validate() is None


def test_load_from_does_not_emit_and_replaces_rows(env):
    tab, _ = env
    new = EventsPlacesSettings(
        place_id="pl1", conditions=[EventCondition(event_type="death"), EventCondition()]
    )
    tab.load_from(new)
    assert tab.emitted == 0
    assert len(tab._rows) == 2
    assert tab._place_filter.selected_place_id() == "pl1"
    assert tab._rows[0].event_type.currentData() == "death"
    tab._add_button.click()
    assert len(new.conditions) == 3


def test_focus_field_hints(env):
    tab, _ = env
    tab._add_button.click()
    tab._add_button.click()
    tab.focus_field("events_places.place")
    assert tab._place_filter.hasFocus()
    tab.focus_field("events_places.condition.1")
    assert tab._rows[1].condition_type.hasFocus()
    tab.focus_field("events_places.condition.9")  # out of range: no error
    tab.focus_field("events_places.condition.x")  # unparsable: no error


def test_event_section_has_scroll_area(env):
    tab, _ = env
    assert isinstance(tab._scroll, QScrollArea)
    assert tab._scroll.widget() is tab._rows_container
    assert tab._scroll.widgetResizable()


def test_event_type_list_and_labels(env):
    tab, _ = env
    tab._add_button.click()
    combo = tab._rows[0].event_type
    items = [(combo.itemData(i), combo.itemText(i)) for i in range(combo.count())]
    assert items[0] == (EVENT_TYPE_ALL, sv.FILTER_ALL_EVENT_TYPES)
    assert items[1:] == sv.ordered_event_type_items()
    assert sorted(k for k, _ in items[1:]) == sorted(sv.EVENT_TYPE_LABELS)
    cond = tab._rows[0].condition_type
    assert [cond.itemText(i) for i in range(cond.count())] == list(
        sv.CONDITION_TYPE_LABELS.values()
    )
    assert tab._add_button.text() == f"+ {sv.FILTER_ADD_CONDITION}"
    assert tab._rows[0].remove_button.text() == sv.FILTER_REMOVE_CONDITION


EXPECTED_EVENT_TYPE_ORDER = [
    "Födelse", "Dop", "Förlovning", "Vigsel", "Död", "Begravning", "Flytt",
    "Emigration", "Immigration", "Adoption", "Adoption upphörde", "Fosterhem",
    "Fosterhem upphörde", "Konfirmation", "Välsignelse", "Kremering", "Examen",
    "Folkräkning", "Namnbyte", "Pension", "Testamente", "Skilsmässa",
    "Skilsmässoansökan", "Första nattvarden", "Anpassad individuell händelse",
    "Anpassad familjehändelse",
]


def test_event_type_combo_order_requirement_10_16(env):
    tab, _ = env
    tab._add_button.click()
    combo = tab._rows[0].event_type
    texts = [combo.itemText(i) for i in range(combo.count())]
    keys = [combo.itemData(i) for i in range(combo.count())]
    assert texts[0] == sv.FILTER_ALL_EVENT_TYPES
    n = len(EXPECTED_EVENT_TYPE_ORDER)
    assert texts[1 : 1 + n] == EXPECTED_EVENT_TYPE_ORDER
    # Unlisted types follow in their existing EVENT_TYPE_LABELS order.
    listed = set(sv.EVENT_TYPE_DISPLAY_ORDER)
    assert keys[1 + n :] == [k for k in sv.EVENT_TYPE_LABELS if k not in listed]
    assert len(set(keys)) == len(keys)
    assert set(keys[1:]) == set(sv.EVENT_TYPE_LABELS)


def test_display_order_tuple_has_only_existing_unique_keys():
    order = sv.EVENT_TYPE_DISPLAY_ORDER
    assert len(set(order)) == len(order)
    assert all(k in sv.EVENT_TYPE_LABELS for k in order)


def test_ordered_items_skip_unknown_keys(monkeypatch):
    monkeypatch.setattr(
        sv, "EVENT_TYPE_DISPLAY_ORDER", ("nonexistent", "death", "birth")
    )
    items = sv.ordered_event_type_items()
    assert [k for k, _ in items[:2]] == ["death", "birth"]
    assert "nonexistent" not in dict(items)
    assert len(items) == len(sv.EVENT_TYPE_LABELS)
