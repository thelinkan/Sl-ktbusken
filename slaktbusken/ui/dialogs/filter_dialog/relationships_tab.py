"""Relationships tab of the filter dialog (Requirements 16, 17).

A pure view over ``RelationshipSettings``: it reads and writes the settings
object and emits ``changed``; all filter logic lives in the model and evaluator.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QVBoxLayout,
    QWidget,
)

from slaktbusken.model.filtering.filter_model import (
    PersonRelationFilter,
    RelationshipSettings,
)
from slaktbusken.model.event import Event
from slaktbusken.model.person import Person
from slaktbusken.ui.dialogs.filter_dialog.widgets.person_selector import (
    FilterPersonSelector,
)
from slaktbusken.ui.swedish_locale import (
    FILTER_ANCESTOR_SECTION,
    FILTER_BIOLOGICAL_PARENTS_LABELS,
    FILTER_DESCENDANT_SECTION,
    FILTER_FIELD_BIOLOGICAL_PARENTS,
    FILTER_FIELD_CHILDREN,
    FILTER_FIELD_PARTNERS,
    FILTER_FIELD_SIBLINGS,
    FILTER_HAS_MISSING_LABELS,
    FILTER_SIBLINGS_LABELS,
    FILTER_INCLUDE_ADOPTIVE,
    FILTER_INCLUDE_FOSTER,
)

# (settings attribute, label, option labels), in display order.
_COMBO_FIELDS = (
    ("biological_parents", FILTER_FIELD_BIOLOGICAL_PARENTS, FILTER_BIOLOGICAL_PARENTS_LABELS),
    ("children", FILTER_FIELD_CHILDREN, FILTER_HAS_MISSING_LABELS),
    ("partners", FILTER_FIELD_PARTNERS, FILTER_HAS_MISSING_LABELS),
    ("siblings", FILTER_FIELD_SIBLINGS, FILTER_SIBLINGS_LABELS),
)


class _RelationSection(QGroupBox):
    """Person selector plus adoptive/foster checkboxes for one relation filter."""

    changed = Signal()

    def __init__(self, title: str, relation: PersonRelationFilter, parent=None) -> None:
        super().__init__(title, parent)
        self._relation = relation
        layout = QVBoxLayout(self)
        self.selector = FilterPersonSelector(parent=self)
        self.adoptive = QCheckBox(FILTER_INCLUDE_ADOPTIVE)
        self.foster = QCheckBox(FILTER_INCLUDE_FOSTER)
        layout.addWidget(self.selector)
        layout.addWidget(self.adoptive)
        layout.addWidget(self.foster)
        self.selector.person_changed.connect(self._on_person)
        self.adoptive.toggled.connect(self._on_adoptive)
        self.foster.toggled.connect(self._on_foster)
        self.load_from(relation)

    def _on_person(self, person_id: Optional[str]) -> None:
        self._relation.person_id = person_id
        self.changed.emit()

    def _on_adoptive(self, checked: bool) -> None:
        self._relation.include_adoptive = checked
        self.changed.emit()

    def _on_foster(self, checked: bool) -> None:
        self._relation.include_foster = checked
        self.changed.emit()

    def load_from(self, relation: PersonRelationFilter) -> None:
        self._relation = relation
        self.selector.set_person_id(relation.person_id)
        for box, value in (
            (self.adoptive, relation.include_adoptive),
            (self.foster, relation.include_foster),
        ):
            box.blockSignals(True)
            box.setChecked(value)
            box.blockSignals(False)


class RelationshipsTab(QWidget):
    """Edits a ``RelationshipSettings`` instance."""

    # Emitted after every user edit.
    changed = Signal()

    def __init__(
        self, settings: RelationshipSettings, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._combos: dict[str, QComboBox] = {}

        outer = QVBoxLayout(self)
        form = QFormLayout()
        outer.addLayout(form)
        for attr, label, options in _COMBO_FIELDS:
            combo = QComboBox()
            for key, text in options.items():
                combo.addItem(text, key)
            combo.currentIndexChanged.connect(
                lambda _i, a=attr: self._on_combo_changed(a)
            )
            self._combos[attr] = combo
            form.addRow(label, combo)

        self._ancestor = _RelationSection(
            FILTER_ANCESTOR_SECTION, settings.ancestor_filter
        )
        self._descendant = _RelationSection(
            FILTER_DESCENDANT_SECTION, settings.descendant_filter
        )
        for section in (self._ancestor, self._descendant):
            section.changed.connect(self.changed)
            outer.addWidget(section)
        outer.addStretch(1)

        self.load_from(settings)

    def _on_combo_changed(self, attr: str) -> None:
        setattr(self._settings, attr, self._combos[attr].currentData())
        self.changed.emit()

    def set_persons(
        self, persons: Iterable[Person], events: Optional[list[Event]] = None
    ) -> None:
        """Refresh both person selectors; stored ids are kept."""
        persons = list(persons)
        self._ancestor.selector.set_persons(persons, events=events)
        self._descendant.selector.set_persons(persons, events=events)

    def load_from(self, settings: RelationshipSettings) -> None:
        """Show ``settings`` in the controls without emitting ``changed``."""
        self._settings = settings
        for attr, combo in self._combos.items():
            combo.blockSignals(True)
            index = combo.findData(getattr(settings, attr))
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)
        self._ancestor.load_from(settings.ancestor_filter)
        self._descendant.load_from(settings.descendant_filter)

    def focus_field(self, hint: str) -> None:
        """Focus the control named by a condition key such as ``relationships.ancestor``."""
        attr = hint.split(".", 1)[-1]
        if attr in self._combos:
            self._combos[attr].setFocus()
        elif attr == "ancestor":
            self._ancestor.selector.setFocus()
        elif attr == "descendant":
            self._descendant.selector.setFocus()
