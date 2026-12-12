"""Från/Till date input for an Event_Condition of the filter dialog.

Two line edits holding ISO text (ÅÅÅÅ, ÅÅÅÅ-MM or ÅÅÅÅ-MM-DD). All parsing is
done by the pure ``model.filtering.date_range`` module; this widget only
holds the text and turns parse errors into the approved Swedish messages.
Unreadable text and a from date after the to date are reported distinctly.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from slaktbusken.model.filtering.date_range import (
    ERROR_FROM_AFTER_TO,
    ERROR_UNREADABLE_FROM,
    ERROR_UNREADABLE_TO,
    DateRangeResult,
    parse_date_range,
)
from slaktbusken.ui import swedish_locale as sv

_PLACEHOLDER = "ÅÅÅÅ-MM-DD"


class FilterDateInput(QWidget):
    """Line-edit pair for an optional from date and an optional to date."""

    # Emitted whenever either text changes (after any edit).
    changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._from_edit = QLineEdit(self)
        self._to_edit = QLineEdit(self)
        self._from_edit.setObjectName("filterDateFromEdit")
        self._to_edit.setObjectName("filterDateToEdit")
        for edit in (self._from_edit, self._to_edit):
            edit.setPlaceholderText(_PLACEHOLDER)
            edit.setClearButtonEnabled(True)
            edit.textChanged.connect(self._on_text_changed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(sv.FILTER_DATE_FROM, self))
        layout.addWidget(self._from_edit)
        layout.addWidget(QLabel(sv.FILTER_DATE_TO, self))
        layout.addWidget(self._to_edit)

    # -- value access ----------------------------------------------------

    def from_text(self) -> Optional[str]:
        """Trimmed from text, or ``None`` when blank (neutral)."""
        return self._text_or_none(self._from_edit)

    def to_text(self) -> Optional[str]:
        """Trimmed to text, or ``None`` when blank (neutral)."""
        return self._text_or_none(self._to_edit)

    def set_dates(self, from_text: Optional[str], to_text: Optional[str]) -> None:
        """Show the given texts without emitting ``changed`` per field."""
        self.blockSignals(True)
        try:
            self._from_edit.setText(from_text or "")
            self._to_edit.setText(to_text or "")
        finally:
            self.blockSignals(False)
        self.changed.emit()

    def clear(self) -> None:
        """Return both fields to the neutral (empty) state."""
        self.set_dates(None, None)

    # -- validation ------------------------------------------------------

    def parse(self) -> DateRangeResult:
        """Parse the current texts with the pure date-range parser."""
        return parse_date_range(self.from_text(), self.to_text())

    def error_message(self, condition_name: str = "") -> Optional[str]:
        """Swedish message for the current input, or ``None`` when valid.

        *condition_name* names the Event_Condition in the order message; the
        unreadable message names the field (Från or Till).
        """
        return self.message_for(self.parse().error, condition_name)

    @staticmethod
    def message_for(error: Optional[str], condition_name: str = "") -> Optional[str]:
        """Map a ``date_range`` ERROR_* constant to its Swedish message."""
        if error is None:
            return None
        if error == ERROR_FROM_AFTER_TO:
            return sv.FILTER_ERROR_DATE_ORDER.format(**{"villkor": condition_name})
        if error == ERROR_UNREADABLE_FROM:
            return sv.FILTER_ERROR_DATE_UNREADABLE.format(**{"fält": sv.FILTER_DATE_FROM})
        if error == ERROR_UNREADABLE_TO:
            return sv.FILTER_ERROR_DATE_UNREADABLE.format(**{"fält": sv.FILTER_DATE_TO})
        return None

    # -- internals -------------------------------------------------------

    @staticmethod
    def _text_or_none(edit: QLineEdit) -> Optional[str]:
        text = edit.text().strip()
        return text or None

    def _on_text_changed(self, _text: str) -> None:
        self.changed.emit()
