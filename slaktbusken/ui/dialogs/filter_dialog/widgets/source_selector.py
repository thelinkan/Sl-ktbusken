"""Source selector of the filter dialog (Requirement 26).

A searchable ``SearchComboBox`` listing the sources of the project by title,
sorted case-insensitively. Like the place selector it has a placeholder entry
meaning no selection, and a stored id without a source stays selected under the
label "(okänd källa)" instead of being cleared. Long titles are fully visible in
the popup (it may be wider than the box) and in the item tooltip.
"""

from __future__ import annotations

from typing import Iterable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from slaktbusken.ui.swedish_locale import (
    FILTER_MISSING_SOURCE,
    FILTER_SOURCE_PLACEHOLDER,
)
from slaktbusken.ui.widgets.search_combo_box import SearchComboBox

PLACEHOLDER_TEXT = FILTER_SOURCE_PLACEHOLDER
UNRESOLVED_TEXT = FILTER_MISSING_SOURCE

_KIND_ROLE = Qt.ItemDataRole.UserRole + 1
_KIND_PLACEHOLDER = "placeholder"
_KIND_SOURCE = "source"
_KIND_UNRESOLVED = "unresolved"

# Room for the scroll bar and item margins in the popup.
_POPUP_PADDING = 48
_POPUP_MAX_WIDTH = 800


class FilterSourceSelector(SearchComboBox):
    """Searchable selection of one source, or no source."""

    def __init__(
        self, sources: Iterable = (), parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self._sources: list = list(sources)
        self._rebuild(None)

    # -- options ------------------------------------------------------------

    def set_sources(self, sources: Iterable) -> None:
        """Replace the offered sources, keeping the selected id.

        A selected source that is no longer offered stays selected as
        "(okänd källa)".
        """
        self._sources = list(sources)
        self._rebuild(self.selected_source_id())

    # -- selection ----------------------------------------------------------

    def selected_source_id(self) -> Optional[str]:
        """Id of the selected source, also an unresolved one; None otherwise."""
        index = self.currentIndex()
        if index < 0:
            return None
        if self.itemData(index, _KIND_ROLE) in (_KIND_SOURCE, _KIND_UNRESOLVED):
            return self.itemData(index)
        return None

    def set_selected_source_id(self, source_id: Optional[str]) -> None:
        """Select a source; None selects the placeholder.

        An id that is not among the sources gets an "(okänd källa)" entry, so
        the stored id is kept.
        """
        self._select(source_id)

    def is_unresolved(self) -> bool:
        """True when the selected source id does not exist among the sources."""
        index = self.currentIndex()
        return index >= 0 and self.itemData(index, _KIND_ROLE) == _KIND_UNRESOLVED

    # -- internals ----------------------------------------------------------

    def _add(self, text: str, data, kind: str, tooltip: str = "") -> None:
        self.addItem(text, data)
        row = self.count() - 1
        self.setItemData(row, kind, _KIND_ROLE)
        if tooltip:
            self.setItemData(row, tooltip, Qt.ItemDataRole.ToolTipRole)

    def _rebuild(self, source_id: Optional[str]) -> None:
        blocked = self.blockSignals(True)
        try:
            self.clear()
            self._add(PLACEHOLDER_TEXT, None, _KIND_PLACEHOLDER)
            entries = sorted(
                ((s.title or "", s.id) for s in self._sources),
                key=lambda e: (e[0].casefold(), e[1]),
            )
            for title, sid in entries:
                self._add(title, sid, _KIND_SOURCE, title)
        finally:
            self.blockSignals(blocked)
        self._update_popup_width()
        self._select(source_id)

    def _update_popup_width(self) -> None:
        """Make the popup wide enough for the longest title (up to a limit)."""
        metrics = self.fontMetrics()
        widest = max(
            (metrics.horizontalAdvance(self.itemText(i)) for i in range(self.count())),
            default=0,
        )
        width = min(widest + _POPUP_PADDING, _POPUP_MAX_WIDTH)
        view = self.view()
        if view is not None:
            view.setMinimumWidth(width)

    def _select(self, source_id: Optional[str]) -> None:
        # Drop an earlier unresolved stand-in; it is re-added when still needed.
        for index in range(self.count() - 1, -1, -1):
            if self.itemData(index, _KIND_ROLE) == _KIND_UNRESOLVED:
                if self.itemData(index) != source_id:
                    self.removeItem(index)
        target = 0
        if source_id:
            found = -1
            for index in range(self.count()):
                if (
                    self.itemData(index, _KIND_ROLE)
                    in (_KIND_SOURCE, _KIND_UNRESOLVED)
                    and self.itemData(index) == source_id
                ):
                    found = index
                    break
            if found < 0:
                self._add(UNRESOLVED_TEXT, source_id, _KIND_UNRESOLVED)
                found = self.count() - 1
            target = found
        self.setCurrentIndex(target)
        self.setEditText(self.itemText(target))
