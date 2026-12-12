"""Research Cases tab of the filter dialog (Requirement 19).

A pure view over ``ResearchSettings``: it reads and writes the settings object
and emits ``changed``. The selectors use the same keys, labels and order as the
previous filter dialog.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QVBoxLayout, QWidget

from slaktbusken.model.filtering.filter_model import (
    RESEARCH_ACTIONS_LABELS,
    RESEARCH_CASES_LABELS,
    RESEARCH_STATUS_FILTER_LABELS,
    ResearchSettings,
)

_NOT_APPLICABLE_TIP = "Gäller inte personer som saknar forskningsärenden."

# (settings attribute, label, options), in display order.
_FIELDS = (
    ("cases", "Ärenden:", RESEARCH_CASES_LABELS),
    ("status", "Status:", RESEARCH_STATUS_FILTER_LABELS),
    ("actions", "Åtgärder:", RESEARCH_ACTIONS_LABELS),
)

_DEPENDENT = ("status", "actions")


class ResearchCasesTab(QWidget):
    """Edits a ``ResearchSettings`` instance."""

    # Emitted after every user edit.
    changed = Signal()

    def __init__(
        self, settings: ResearchSettings, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._combos: dict[str, QComboBox] = {}

        outer = QVBoxLayout(self)
        form = QFormLayout()
        outer.addLayout(form)
        for attr, label, options in _FIELDS:
            combo = QComboBox()
            for key, text in options.items():
                combo.addItem(text, key)
            combo.currentIndexChanged.connect(
                lambda _i, a=attr: self._on_combo_changed(a)
            )
            self._combos[attr] = combo
            form.addRow(label, combo)
        outer.addStretch(1)

        self.load_from(settings)

    def _apply_dependency(self) -> None:
        """Reset and disable Status/Actions when Cases is "none"; else enable."""
        applicable = self._combos["cases"].currentData() != "none"
        for attr in _DEPENDENT:
            combo = self._combos[attr]
            if not applicable:
                combo.blockSignals(True)
                combo.setCurrentIndex(0)
                combo.blockSignals(False)
                setattr(self._settings, attr, combo.currentData())
            combo.setEnabled(applicable)
            combo.setToolTip("" if applicable else _NOT_APPLICABLE_TIP)

    def _on_combo_changed(self, attr: str) -> None:
        setattr(self._settings, attr, self._combos[attr].currentData())
        if attr == "cases":
            self._apply_dependency()
        self.changed.emit()

    def load_from(self, settings: ResearchSettings) -> None:
        """Show ``settings`` in the controls without emitting ``changed``."""
        self._settings = settings
        for attr, combo in self._combos.items():
            combo.blockSignals(True)
            index = combo.findData(getattr(settings, attr))
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)
        self._apply_dependency()

    def focus_field(self, hint: str) -> None:
        """Focus the control named by a condition key such as ``research.status``."""
        attr = hint.split(".", 1)[-1]
        if attr in self._combos:
            self._combos[attr].setFocus()
