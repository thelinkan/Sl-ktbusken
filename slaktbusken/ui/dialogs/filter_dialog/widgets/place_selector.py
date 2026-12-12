"""Place selector of the filter dialog.

It is the searchable ``SearchComboBox`` that the event editor uses for the place
of an event: every place of the project in its full hierarchy ("Ljusdals kyrka,
Ljusdal, Gävleborgs län, Sverige"), sorted alphabetically, matched by substring,
and no free text. The selector adds three things the filter needs:

* a placeholder entry "— Välj plats —" meaning no selection,
* an unresolved id (a place that no longer exists) stays selected under the
  label "(okänd plats)" instead of being cleared,
* optional filter-specific entries (such as "Har plats" / "Saknar plats") that
  are offered next to the places but are never places.
"""

from __future__ import annotations

from typing import Iterable, Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from slaktbusken.ui.widgets.search_combo_box import SearchComboBox

PLACEHOLDER_TEXT = "— Välj plats —"
UNRESOLVED_TEXT = "(okänd plats)"

_KIND_ROLE = Qt.ItemDataRole.UserRole + 1
_KIND_PLACEHOLDER = "placeholder"
_KIND_EXTRA = "extra"
_KIND_PLACE = "place"
_KIND_UNRESOLVED = "unresolved"


def format_place_hierarchy(place, places_by_id: dict) -> str:
    """The place name followed by its parents, most specific first.

    Same format as the event editor. A parent cycle or a missing parent ends
    the path.
    """
    parts = [place.name]
    visited = {place.id}
    current = place
    while current.parent_place_id:
        parent = places_by_id.get(current.parent_place_id)
        if parent is None or parent.id in visited:
            break
        parts.append(parent.name)
        visited.add(parent.id)
        current = parent
    return ", ".join(parts)


class FilterPlaceSelector(SearchComboBox):
    """Searchable selection of one place, or of a filter-specific entry.

    ``extra_entries`` is an opt-in list of ``(key, label)`` pairs shown after the
    placeholder. They are reported by ``selected_extra()`` and never by
    ``selected_place_id()``. Without them the selector offers only places.
    """

    def __init__(
        self,
        places: Iterable = (),
        extra_entries: Sequence[tuple[str, str]] = (),
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._places: list = list(places)
        self._extra_entries: list[tuple[str, str]] = list(extra_entries)
        self._rebuild(None, None)

    # ------------------------------------------------------------------
    # Options
    # ------------------------------------------------------------------

    def set_places(self, places: Iterable) -> None:
        """Replace the offered places, keeping the current selection.

        A selected place that is no longer offered stays selected as
        "(okänd plats)".
        """
        self._places = list(places)
        self._rebuild(self.selected_place_id(), self.selected_extra())

    def set_extra_entries(self, entries: Sequence[tuple[str, str]]) -> None:
        """Replace the filter-specific entries, keeping the current selection."""
        self._extra_entries = list(entries)
        self._rebuild(self.selected_place_id(), self.selected_extra())

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------

    def selected_place_id(self) -> Optional[str]:
        """Id of the selected place, also an unresolved one; None otherwise."""
        index = self.currentIndex()
        if index < 0:
            return None
        if self.itemData(index, _KIND_ROLE) in (_KIND_PLACE, _KIND_UNRESOLVED):
            return self.itemData(index)
        return None

    def selected_extra(self) -> Optional[str]:
        """Key of the selected filter-specific entry, or None."""
        index = self.currentIndex()
        if index >= 0 and self.itemData(index, _KIND_ROLE) == _KIND_EXTRA:
            return self.itemData(index)
        return None

    def set_selected_place_id(self, place_id: Optional[str]) -> None:
        """Select a place; None selects the placeholder.

        An id that is not among the places gets an "(okänd plats)" entry, so
        the stored id is kept.
        """
        self._select(place_id, None)

    def set_selected_extra(self, key: Optional[str]) -> None:
        """Select a filter-specific entry; an unknown key selects the placeholder."""
        self._select(None, key)

    def is_unresolved(self) -> bool:
        """True when the selected place id does not exist among the places."""
        index = self.currentIndex()
        return index >= 0 and self.itemData(index, _KIND_ROLE) == _KIND_UNRESOLVED

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _add(self, text: str, data, kind: str) -> None:
        self.addItem(text, data)
        self.setItemData(self.count() - 1, kind, _KIND_ROLE)

    def _rebuild(self, place_id: Optional[str], extra_key: Optional[str]) -> None:
        blocked = self.blockSignals(True)
        try:
            self.clear()
            self._add(PLACEHOLDER_TEXT, None, _KIND_PLACEHOLDER)
            for key, label in self._extra_entries:
                self._add(label, key, _KIND_EXTRA)
            by_id = {p.id: p for p in self._places}
            entries = [(format_place_hierarchy(p, by_id), p.id) for p in self._places]
            entries.sort(key=lambda e: (e[0].lower(), e[1]))
            for display, pid in entries:
                self._add(display, pid, _KIND_PLACE)
        finally:
            self.blockSignals(blocked)
        self._select(place_id, extra_key, emit=True)

    def _select(
        self, place_id: Optional[str], extra_key: Optional[str], emit: bool = True
    ) -> None:
        # Drop an earlier unresolved stand-in; it is re-added when still needed.
        for index in range(self.count() - 1, -1, -1):
            if self.itemData(index, _KIND_ROLE) == _KIND_UNRESOLVED:
                if self.itemData(index) != place_id:
                    self.removeItem(index)
        target = 0
        if extra_key is not None:
            for index in range(self.count()):
                if (
                    self.itemData(index, _KIND_ROLE) == _KIND_EXTRA
                    and self.itemData(index) == extra_key
                ):
                    target = index
                    break
        elif place_id:
            found = -1
            for index in range(self.count()):
                if self.itemData(index, _KIND_ROLE) in (
                    _KIND_PLACE,
                    _KIND_UNRESOLVED,
                ) and self.itemData(index) == place_id:
                    found = index
                    break
            if found < 0:
                self._add(UNRESOLVED_TEXT, place_id, _KIND_UNRESOLVED)
                found = self.count() - 1
            target = found
        self.setCurrentIndex(target)
        self.setEditText(self.itemText(target))
