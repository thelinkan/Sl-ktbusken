"""General tab of the filter dialog (Requirements 7, 8).

A pure view over ``GeneralSettings``: it reads and writes the settings object
and emits ``changed``; all filter logic lives in the model and evaluator.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QLineEdit, QWidget

from slaktbusken.model.filtering.filter_model import GENDER_ALL, GeneralSettings
from slaktbusken.ui.swedish_locale import (
    FILTER_FIELD_BIRTH_SURNAME,
    FILTER_FIELD_GENDER,
    FILTER_FIELD_GIVEN,
    FILTER_FIELD_NOTES,
    FILTER_FIELD_OCCUPATION,
    FILTER_FIELD_SURNAME,
    FILTER_FIELD_TITLE,
    FILTER_GENDER_ALL,
    SEX_LABELS,
)

NAME_MAX_LENGTH = 100
LONG_TEXT_MAX_LENGTH = 500

# (settings attribute, label, max length), in display order.
_TEXT_FIELDS = (
    ("given", FILTER_FIELD_GIVEN, NAME_MAX_LENGTH),
    ("surname", FILTER_FIELD_SURNAME, NAME_MAX_LENGTH),
    ("birth_surname", FILTER_FIELD_BIRTH_SURNAME, NAME_MAX_LENGTH),
)
_LONG_FIELDS = (
    ("title", FILTER_FIELD_TITLE, LONG_TEXT_MAX_LENGTH),
    ("occupation", FILTER_FIELD_OCCUPATION, LONG_TEXT_MAX_LENGTH),
    ("notes", FILTER_FIELD_NOTES, LONG_TEXT_MAX_LENGTH),
)


class GeneralTab(QWidget):
    """Edits a ``GeneralSettings`` instance."""

    # Emitted after every user edit.
    changed = Signal()

    def __init__(
        self, settings: GeneralSettings, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._edits: dict[str, QLineEdit] = {}

        layout = QFormLayout(self)
        for attr, label, limit in _TEXT_FIELDS:
            layout.addRow(label, self._make_edit(attr, limit))

        self._gender = QComboBox()
        self._gender.addItem(FILTER_GENDER_ALL, GENDER_ALL)
        for code in ("M", "F", "X", "U"):
            self._gender.addItem(SEX_LABELS[code], code)
        self._gender.currentIndexChanged.connect(self._on_gender_changed)
        layout.addRow(FILTER_FIELD_GENDER, self._gender)

        for attr, label, limit in _LONG_FIELDS:
            layout.addRow(label, self._make_edit(attr, limit))

        self.load_from(settings)

    def _make_edit(self, attr: str, limit: int) -> QLineEdit:
        edit = QLineEdit()
        edit.setMaxLength(limit)
        edit.textEdited.connect(lambda text, a=attr: self._on_text_edited(a, text))
        self._edits[attr] = edit
        return edit

    def _on_text_edited(self, attr: str, text: str) -> None:
        setattr(self._settings, attr, text)
        self.changed.emit()

    def _on_gender_changed(self, _index: int) -> None:
        self._settings.gender = self._gender.currentData()
        self.changed.emit()

    def load_from(self, settings: GeneralSettings) -> None:
        """Show ``settings`` in the controls without emitting ``changed``."""
        self._settings = settings
        for attr, edit in self._edits.items():
            edit.blockSignals(True)
            edit.setText(getattr(settings, attr))
            edit.blockSignals(False)
        self._gender.blockSignals(True)
        index = self._gender.findData(settings.gender)
        self._gender.setCurrentIndex(index if index >= 0 else 0)
        self._gender.blockSignals(False)

    def focus_field(self, hint: str) -> None:
        """Focus the control named by a condition key such as ``general.given``."""
        attr = hint.split(".", 1)[-1]
        if attr == "gender":
            self._gender.setFocus()
        elif attr in self._edits:
            self._edits[attr].setFocus()
