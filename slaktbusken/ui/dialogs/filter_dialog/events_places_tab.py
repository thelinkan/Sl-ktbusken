"""Events and Places tab of the filter dialog (Requirements 9, 10, 12-15).

``EventsPlacesTab`` is the only class holding this tab's logic. It reads and
writes the ``EventsPlacesSettings`` object and emits ``changed``.
``EventConditionRow`` is a dumb row view owned by the tab: it shows and reports
the values of one ``EventCondition`` and knows nothing about the settings.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from slaktbusken.model.filtering.event_condition import (
    EVENT_TYPE_ALL,
    MAXIMUM_EVENT_CONDITIONS,
    EventCondition,
)
from slaktbusken.model.filtering.filter_model import EventsPlacesSettings
from slaktbusken.ui.dialogs.filter_dialog.widgets.date_input import FilterDateInput
from slaktbusken.ui.dialogs.filter_dialog.widgets.place_selector import (
    FilterPlaceSelector,
)
from slaktbusken.ui.dialogs.filter_dialog.widgets.source_selector import (
    FilterSourceSelector,
)
from slaktbusken.ui.swedish_locale import (
    CONDITION_TYPE_LABELS,
    ordered_event_type_items,
    FILTER_ADD_CONDITION,
    FILTER_ADD_CONDITION_DISABLED_TOOLTIP,
    FILTER_ALL_EVENT_TYPES,
    FILTER_CAUSE_OF_DEATH_OPTION_LABELS,
    FILTER_CAUSE_OF_DEATH_PLACEHOLDER,
    FILTER_EVENT_CONDITIONS_HEADING,
    FILTER_FIELD_PLACE,
    FILTER_FIELD_SOURCE,
    FILTER_PLACE_OPTION_LABELS,
    FILTER_REMOVE_CONDITION,
    FILTER_SOURCE_OPTION_LABELS,
)

_PLACE_HINT = "events_places.place"
_SOURCE_HINT = "events_places.source"
_CONDITION_HINT_PREFIX = "events_places.condition."

# Place option keys that are not a concrete place.
_PLACE_EXTRAS = (
    ("has", FILTER_PLACE_OPTION_LABELS["has"]),
    ("missing", FILTER_PLACE_OPTION_LABELS["missing"]),
)

_SOURCE_LABEL = "Källa"
_CAUSE_LABEL = "Dödsorsak"


def _fill_combo(combo: QComboBox, options: dict[str, str]) -> None:
    for key, text in options.items():
        combo.addItem(text, key)


def _select_data(combo: QComboBox, key: str) -> None:
    index = combo.findData(key)
    combo.setCurrentIndex(index if index >= 0 else 0)


class EventConditionRow(QFrame):
    """View of one Event_Condition; reports edits through ``edited``/``remove_requested``."""

    edited = Signal()
    remove_requested = Signal()

    def __init__(self, places: Iterable = (), parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self._loading = False

        self.condition_type = QComboBox(self)
        _fill_combo(self.condition_type, CONDITION_TYPE_LABELS)
        self.event_type = QComboBox(self)
        self.event_type.addItem(FILTER_ALL_EVENT_TYPES, EVENT_TYPE_ALL)
        for key, text in ordered_event_type_items():
            self.event_type.addItem(text, key)
        self.date_input = FilterDateInput(self)
        self.place = FilterPlaceSelector(places, _PLACE_EXTRAS, parent=self)
        self.source = QComboBox(self)
        _fill_combo(self.source, FILTER_SOURCE_OPTION_LABELS)
        self.cause_option = QComboBox(self)
        _fill_combo(self.cause_option, FILTER_CAUSE_OF_DEATH_OPTION_LABELS)
        self.cause_text = QLineEdit(self)
        self.cause_text.setPlaceholderText(FILTER_CAUSE_OF_DEATH_PLACEHOLDER)
        self.remove_button = QPushButton(FILTER_REMOVE_CONDITION, self)

        self._place_label = QLabel(f"{FILTER_FIELD_PLACE}:", self)
        self._source_label = QLabel(f"{_SOURCE_LABEL}:", self)
        self._cause_label = QLabel(f"{_CAUSE_LABEL}:", self)

        top = QHBoxLayout()
        top.addWidget(self.condition_type)
        top.addWidget(self.event_type, 1)
        top.addWidget(self.date_input, 2)
        place_line = QHBoxLayout()
        place_line.addWidget(self._place_label)
        place_line.addWidget(self.place, 1)
        place_line.addWidget(self._source_label)
        place_line.addWidget(self.source)
        cause_line = QHBoxLayout()
        cause_line.addWidget(self._cause_label)
        cause_line.addWidget(self.cause_option)
        cause_line.addWidget(self.cause_text, 1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.remove_button)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(place_line)
        layout.addLayout(cause_line)
        layout.addLayout(bottom)

        self.condition_type.currentIndexChanged.connect(self._on_edit)
        self.event_type.currentIndexChanged.connect(self._on_edit)
        self.date_input.changed.connect(self._on_edit)
        self.place.currentIndexChanged.connect(self._on_edit)
        self.source.currentIndexChanged.connect(self._on_edit)
        self.cause_option.currentIndexChanged.connect(self._on_edit)
        self.cause_text.textChanged.connect(self._on_edit)
        self.remove_button.clicked.connect(self.remove_requested)

    # -- editing ---------------------------------------------------------

    def _on_edit(self, *_args) -> None:
        if self._loading:
            return
        self._update_visibility()
        self.edited.emit()

    def _update_visibility(self) -> None:
        probe = self.to_condition()
        details = probe.details_visible()
        for widget in (
            self.date_input,
            self.place,
            self.source,
            self._place_label,
            self._source_label,
        ):
            widget.setVisible(details)
        cause = probe.cause_of_death_visible()
        self._cause_label.setVisible(cause)
        self.cause_option.setVisible(cause)
        self.cause_text.setVisible(cause and probe.cause_of_death_option == "specific")

    def set_places(self, places: Iterable) -> None:
        self._loading = True
        try:
            self.place.set_places(places)
        finally:
            self._loading = False

    def show_condition(self, condition: EventCondition) -> None:
        """Show ``condition`` without emitting ``edited``."""
        self._loading = True
        try:
            _select_data(self.condition_type, condition.condition_type)
            _select_data(self.event_type, condition.event_type)
            self.date_input.set_dates(condition.date_from, condition.date_to)
            if condition.place_option in ("has", "missing"):
                self.place.set_selected_extra(condition.place_option)
            else:
                self.place.set_selected_place_id(
                    condition.place_id if condition.place_option == "specific" else None
                )
            _select_data(self.source, condition.source_option)
            _select_data(self.cause_option, condition.cause_of_death_option)
            self.cause_text.setText(condition.cause_of_death_text)
        finally:
            self._loading = False
        self._update_visibility()

    def to_condition(self) -> EventCondition:
        """The values currently shown (hidden fields keep theirs)."""
        extra = self.place.selected_extra()
        place_id = self.place.selected_place_id()
        if extra is not None:
            place_option, place_id = extra, None
        elif place_id is not None:
            place_option = "specific"
        else:
            place_option = "empty"
        return EventCondition(
            condition_type=self.condition_type.currentData(),
            event_type=self.event_type.currentData(),
            date_from=self.date_input.from_text(),
            date_to=self.date_input.to_text(),
            place_option=place_option,
            place_id=place_id,
            source_option=self.source.currentData(),
            cause_of_death_option=self.cause_option.currentData(),
            cause_of_death_text=self.cause_text.text(),
        )

    def focus_first(self) -> None:
        self.condition_type.setFocus()


class EventsPlacesTab(QWidget):
    """Edits an ``EventsPlacesSettings`` instance."""

    # Emitted after every user edit.
    changed = Signal()

    def __init__(
        self, settings: EventsPlacesSettings, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._places: list = []
        self._rows: list[EventConditionRow] = []
        self._loading = False

        outer = QVBoxLayout(self)
        form = QFormLayout()
        self._place_filter = FilterPlaceSelector(parent=self)
        form.addRow(f"{FILTER_FIELD_PLACE}:", self._place_filter)
        self._source_filter = FilterSourceSelector(parent=self)
        form.addRow(f"{FILTER_FIELD_SOURCE}:", self._source_filter)
        outer.addLayout(form)

        header = QHBoxLayout()
        header.addWidget(QLabel(FILTER_EVENT_CONDITIONS_HEADING, self))
        header.addStretch(1)
        self._add_button = QPushButton(f"+ {FILTER_ADD_CONDITION}", self)
        header.addWidget(self._add_button)
        outer.addLayout(header)

        self._rows_container = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_container)
        self._rows_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setWidget(self._rows_container)
        outer.addWidget(self._scroll, 1)

        self._place_filter.currentIndexChanged.connect(self._on_place_changed)
        self._source_filter.currentIndexChanged.connect(self._on_source_changed)
        self._add_button.clicked.connect(self._on_add)

        self.load_from(settings)

    # -- model <-> view --------------------------------------------------

    def _on_place_changed(self, _index: int) -> None:
        if self._loading:
            return
        self._settings.place_id = self._place_filter.selected_place_id()
        self.changed.emit()

    def _on_source_changed(self, _index: int) -> None:
        if self._loading:
            return
        self._settings.source_id = self._source_filter.selected_source_id()
        self.changed.emit()

    def _on_add(self) -> None:
        if not self._settings.add_condition():
            return
        self._rebuild_rows()
        self.changed.emit()

    def _on_remove(self, row: EventConditionRow) -> None:
        if row not in self._rows:
            return
        self._settings.remove_condition(self._rows.index(row))
        self._rebuild_rows()
        self.changed.emit()

    def _on_row_edited(self, row: EventConditionRow) -> None:
        if row not in self._rows:
            return
        self._settings.conditions[self._rows.index(row)] = row.to_condition()
        self.changed.emit()

    def _rebuild_rows(self) -> None:
        for row in self._rows:
            self._rows_layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        self._rows = []
        for condition in self._settings.conditions:
            row = EventConditionRow(self._places, self._rows_container)
            row.show_condition(condition)
            row.edited.connect(lambda r=row: self._on_row_edited(r))
            row.remove_requested.connect(lambda r=row: self._on_remove(r))
            self._rows_layout.addWidget(row)
            self._rows.append(row)
        self._update_add_button()

    def _update_add_button(self) -> None:
        full = len(self._settings.conditions) >= MAXIMUM_EVENT_CONDITIONS
        self._add_button.setEnabled(not full)
        self._add_button.setToolTip(FILTER_ADD_CONDITION_DISABLED_TOOLTIP if full else "")

    # -- public API ------------------------------------------------------

    def set_places(self, places: Iterable) -> None:
        """Refresh every place selector; stored ids are kept."""
        self._places = list(places)
        self._loading = True
        try:
            self._place_filter.set_places(self._places)
        finally:
            self._loading = False
        for row in self._rows:
            row.set_places(self._places)

    def set_sources(self, sources: Iterable) -> None:
        """Refresh the source selector; the stored id is kept."""
        self._loading = True
        try:
            self._source_filter.set_sources(sources)
        finally:
            self._loading = False

    def load_from(self, settings: EventsPlacesSettings) -> None:
        """Show ``settings`` in the controls without emitting ``changed``."""
        self._settings = settings
        self._loading = True
        try:
            self._place_filter.set_selected_place_id(settings.place_id)
            self._source_filter.set_selected_source_id(settings.source_id)
        finally:
            self._loading = False
        self._rebuild_rows()

    def validate(self) -> Optional[str]:
        """First Swedish date error of a visible condition, or ``None``."""
        for number, row in enumerate(self._rows, start=1):
            if not row.to_condition().details_visible():
                continue
            name = f"{FILTER_EVENT_CONDITIONS_HEADING} {number}"
            message = row.date_input.error_message(name)
            if message:
                return message
        return None

    def focus_field(self, hint: str) -> None:
        """Focus the Place_Filter or the row named by a condition key."""
        if hint == _PLACE_HINT:
            self._place_filter.setFocus()
        elif hint == _SOURCE_HINT:
            self._source_filter.setFocus()
        elif hint.startswith(_CONDITION_HINT_PREFIX):
            try:
                index = int(hint[len(_CONDITION_HINT_PREFIX):])
            except ValueError:
                return
            if 0 <= index < len(self._rows):
                row = self._rows[index]
                self._scroll.ensureWidgetVisible(row)
                row.focus_first()
