"""Person selector for the filter dialog.

Wraps the existing ``PersonSearchWidget`` (which is left unchanged) and adds:

* an optional candidate restriction (the DNA_Match_Filter offers only persons
  with a ``DnaProfile``),
* the placeholder "— Välj person —",
* a stored person id that is kept when it cannot be resolved among the
  candidates; the widget then shows "(saknad person)" instead of clearing it.

Covers Requirements 17.1, 17.2, 17.15, 18.4, 18.5, 23.7, 23.8.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QVBoxLayout, QWidget

from slaktbusken.model.event import Event
from slaktbusken.model.person import Person
from slaktbusken.ui.swedish_locale import (
    FILTER_MISSING_PERSON,
    FILTER_NAMELESS_PERSON,
    FILTER_PERSON_PLACEHOLDER,
)
from slaktbusken.ui.widgets.person_list_widget import person_labels_with_years
from slaktbusken.ui.widgets.person_search_widget import PersonSearchWidget


def filter_person_labels(
    persons: Iterable[Person], events: Optional[list[Event]] = None
) -> dict[str, str]:
    """Display text per person id: the standard label, never an internal id.

    Uses the same helper as the standard person pickers (name with birth and
    death years). A person without any name text gets "(namnlös person)"
    instead of the id the standard helper would show.
    """
    persons = list(persons)
    labels = person_labels_with_years(persons, events)
    for person in persons:
        has_name = any(
            f"{n.given.replace('*', '')} {n.surname}".strip() for n in person.names[:1]
        )
        if not has_name:
            labels[person.id] = FILTER_NAMELESS_PERSON
    return labels


class FilterPersonSelector(QWidget):
    """Select one person for a filter condition.

    Args:
        candidate_ids: Optional restriction. When not ``None``, only persons
            whose id is in this collection are offered. ``None`` offers all.
        parent: Optional parent widget.
    """

    #: Emitted with the new person id, or ``None`` when the selection is cleared.
    person_changed = Signal(object)

    def __init__(
        self,
        candidate_ids: Optional[Collection[str]] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self._person_id: Optional[str] = None
        self._all_persons: list[Person] = []
        self._labels: dict[str, str] = {}
        self._candidate_ids: Optional[frozenset[str]] = (
            None if candidate_ids is None else frozenset(candidate_ids)
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self._search = PersonSearchWidget(self)
        line_edit = self._search.findChild(QLineEdit)
        if line_edit is not None:
            line_edit.setPlaceholderText(FILTER_PERSON_PLACEHOLDER)
        layout.addWidget(self._search)

        self._missing_label = QLabel(FILTER_MISSING_PERSON, self)
        self._missing_label.setVisible(False)
        layout.addWidget(self._missing_label)

        self._search.person_selected.connect(self._on_person_selected)
        self._search.person_cleared.connect(self._on_person_cleared)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_persons(
        self,
        persons: Iterable[Person],
        candidate_ids: Optional[Collection[str]] = None,
        *,
        restrict: bool | None = None,
        events: Optional[list[Event]] = None,
    ) -> None:
        """Refresh the offered persons without changing the stored id.

        Args:
            persons: All persons of the project.
            candidate_ids: If given, replaces the candidate restriction.
            restrict: Pass ``True`` with ``candidate_ids`` to set a
                restriction; ``False`` removes it. Normally omitted: a given
                ``candidate_ids`` implies a restriction.
            events: All events of the project, used for the birth and death
                years in the labels. Without them only names are shown.
        """
        self._all_persons = list(persons)
        self._labels = filter_person_labels(self._all_persons, events)
        if restrict is False:
            self._candidate_ids = None
        elif candidate_ids is not None:
            self._candidate_ids = frozenset(candidate_ids)
        self._refresh()

    def set_candidate_ids(self, candidate_ids: Optional[Collection[str]]) -> None:
        """Set or remove (``None``) the candidate restriction and refresh."""
        self._candidate_ids = (
            None if candidate_ids is None else frozenset(candidate_ids)
        )
        self._refresh()

    def set_person_id(self, person_id: Optional[str]) -> None:
        """Set the stored id programmatically (no ``person_changed`` signal).

        An id that is not among the candidates is kept and shown as
        "(saknad person)".
        """
        self._person_id = person_id
        self._refresh()

    def person_id(self) -> Optional[str]:
        """Return the stored person id, also when it is unresolved."""
        return self._person_id

    def is_missing(self) -> bool:
        """Return True if a stored id cannot be resolved among the candidates."""
        return self._person_id is not None and not self._is_resolved(self._person_id)

    def missing_text(self) -> str:
        """Return the visible missing-person text, or '' when none is shown."""
        return FILTER_MISSING_PERSON if self.is_missing() else ""

    def clear(self) -> None:
        """Clear the stored id programmatically (no signal)."""
        self.set_person_id(None)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _offered_persons(self) -> list[Person]:
        if self._candidate_ids is None:
            return self._all_persons
        return [p for p in self._all_persons if p.id in self._candidate_ids]

    def _is_resolved(self, person_id: str) -> bool:
        return any(p.id == person_id for p in self._offered_persons())

    def _refresh(self) -> None:
        """Sync the inner widget and missing label with the stored id."""
        offered = self._offered_persons()
        pid = self._person_id
        self._search.blockSignals(True)
        try:
            if pid is not None and any(p.id == pid for p in offered):
                self._search.set_selected_person(
                    pid, offered, self._labels, show_ids=False
                )
            else:
                # Inner widget cannot hold an unresolved id: show it empty and
                # keep the id here.
                self._search.set_persons(offered, self._labels, show_ids=False)
                self._search.clear_selection()
        finally:
            self._search.blockSignals(False)
        self._missing_label.setVisible(self.is_missing())

    def _on_person_selected(self, person_id: str) -> None:
        self._person_id = person_id
        self._missing_label.setVisible(False)
        self.person_changed.emit(person_id)

    def _on_person_cleared(self) -> None:
        self._person_id = None
        self._missing_label.setVisible(False)
        self.person_changed.emit(None)
