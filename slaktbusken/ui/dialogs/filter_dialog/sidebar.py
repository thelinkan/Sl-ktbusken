"""Active filters sidebar of the filter dialog (Requirements 4, 5).

The Sidebar keeps no copy of the conditions: ``refresh()`` rebuilds the
entries from ``FilterModel.active_conditions()`` each time it is called.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from slaktbusken.model.filtering.filter_model import (
    ActiveCondition,
    FilterModel,
    truncate_description,
)
from slaktbusken.ui.swedish_locale import (
    FILTER_MISSING_PERSON,
    FILTER_MISSING_PLACE,
    FILTER_MISSING_SOURCE,
    FILTER_SIDEBAR_AND_NOTE,
    FILTER_SIDEBAR_CLEAR_ALL,
    FILTER_SIDEBAR_HEADING,
    FILTER_SIDEBAR_REMOVE_TOOLTIP,
)

# Condition keys whose description is "<label>: <id>", mapped to the text
# shown when the id cannot be resolved.
_PLACE_KEYS = {"events_places.place"}
_PERSON_KEYS = {
    "relationships.ancestor",
    "relationships.descendant",
    "dna_clusters.match",
}
_SOURCE_KEYS = {"events_places.source"}
_VALUE_SEPARATOR = ": "

# A source title is shortened to this many characters before the "…" so that
# the entry stays within the description limit; the tooltip has the full title.
SOURCE_TITLE_MAX_LENGTH = 60

NameResolver = Callable[[str], Optional[str]]
# Returns the full title of the source with the id, or None when unknown.
SourceResolver = Callable[[str], Optional[str]]


_ZERO_WIDTH_SPACE = "\u200b"
# Words longer than this get a break opportunity after every character so a
# long token (e.g. "Dla:371") can wrap instead of widening the sidebar.
_LONG_WORD_LENGTH = 12


def _with_break_opportunities(text: str) -> str:
    """Insert zero-width spaces into long unbroken words (display only)."""
    parts = text.split(" ")
    return " ".join(
        _ZERO_WIDTH_SPACE.join(part) if len(part) > _LONG_WORD_LENGTH else part
        for part in parts
    )


class SidebarEntryLabel(QLabel):
    """Word-wrapping, keyboard-focusable label that acts like a flat button."""

    clicked = Signal()

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._real_text = text
        super().setText(_with_break_opportunities(text))
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumWidth(0)
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setAccessibleName(text)
        self.setStyleSheet(
            "QLabel#sidebarEntry { padding: 3px 4px; border-radius: 3px; }"
            "QLabel#sidebarEntry:hover { background: palette(midlight); }"
            "QLabel#sidebarEntry:focus { border: 1px solid palette(highlight); }"
        )

    def text(self) -> str:  # type: ignore[override]
        """The real text, without the inserted zero-width spaces."""
        return self._real_text

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._real_text = text
        super().setText(_with_break_opportunities(text))
        self.setAccessibleName(text)

    def click(self) -> None:
        self.clicked.emit()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        inside = self.rect().contains(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and inside:
            self.click()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)


class Sidebar(QWidget):
    """Lists the active conditions of a ``FilterModel``."""

    # (tab, focus_hint) of the clicked entry.
    condition_selected = Signal(str, str)
    # A single condition was reset/removed; tab controls must be reloaded.
    condition_removed = Signal()
    # "Clear all filters" was used; all tab controls must be reloaded.
    cleared_all = Signal()

    def __init__(
        self,
        model: FilterModel,
        name_resolver: Optional[NameResolver] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._name_resolver = name_resolver
        self._source_resolver: Optional[SourceResolver] = None

        layout = QVBoxLayout(self)
        self._heading = QLabel()
        font = self._heading.font()
        font.setBold(True)
        self._heading.setFont(font)
        layout.addWidget(self._heading)

        self._and_note = QLabel(FILTER_SIDEBAR_AND_NOTE)
        self._and_note.setWordWrap(True)
        layout.addWidget(self._and_note)

        self._entries_widget = QWidget()
        self._entries_layout = QVBoxLayout(self._entries_widget)
        self._entries_layout.setContentsMargins(0, 0, 0, 0)
        self._entries_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll = scroll
        self._entries_widget.setMinimumWidth(0)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self._entries_widget)
        layout.addWidget(scroll, 1)

        self._clear_all = QPushButton(FILTER_SIDEBAR_CLEAR_ALL)
        self._clear_all.setFlat(True)
        self._clear_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_all.clicked.connect(self._on_clear_all)
        layout.addWidget(self._clear_all)

        self.refresh()

    # -- public API ---------------------------------------------------------

    def set_model(self, model: FilterModel) -> None:
        """Switch to another model (e.g. after Cancel) and redisplay."""
        self._model = model
        self.refresh()

    def set_name_resolver(self, resolver: Optional[NameResolver]) -> None:
        self._name_resolver = resolver

    def set_source_resolver(self, resolver: Optional[SourceResolver]) -> None:
        """Set the lookup of full source titles for the source entry."""
        self._source_resolver = resolver

    def entry_tooltips(self) -> list[str]:
        """Tooltips of the entries in order (for tests)."""
        return [button.toolTip() for button in self._entry_buttons()]

    def entry_texts(self) -> list[str]:
        """Displayed descriptions in order (for tests and accessibility)."""
        return [button.text() for button in self._entry_buttons()]

    def refresh(self) -> None:
        """Rebuild heading and entries from the model."""
        conditions = self._model.active_conditions()
        self._heading.setText(FILTER_SIDEBAR_HEADING.format(count=len(conditions)))
        self._and_note.setVisible(bool(conditions))

        while self._entries_layout.count() > 1:
            item = self._entries_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        for index, condition in enumerate(conditions):
            self._entries_layout.insertWidget(index, self._make_entry(condition))

    # -- internals ----------------------------------------------------------

    def _entry_buttons(self) -> list[SidebarEntryLabel]:
        return self._entries_widget.findChildren(
            SidebarEntryLabel, "sidebarEntry", Qt.FindChildOption.FindChildrenRecursively
        )

    def _source_texts(self, condition: ActiveCondition) -> tuple[str, str]:
        """(entry text, full text) of the source entry."""
        resolver = self._source_resolver
        label, separator, value = condition.description.partition(_VALUE_SEPARATOR)
        if resolver is None or not separator:
            return condition.description, condition.tooltip or condition.description
        title = resolver(value)
        if title is None:
            text = f"{label}{separator}{FILTER_MISSING_SOURCE}"
            return text, text
        full = f"{label}{separator}{title}"
        if len(title) > SOURCE_TITLE_MAX_LENGTH:
            title = title[:SOURCE_TITLE_MAX_LENGTH] + "…"
        return truncate_description(f"{label}{separator}{title}"), full

    def _display_text(self, condition: ActiveCondition) -> str:
        key = condition.key
        resolver = self._name_resolver
        if resolver is None or (key not in _PLACE_KEYS and key not in _PERSON_KEYS):
            return condition.description
        label, separator, value = condition.description.partition(_VALUE_SEPARATOR)
        if not separator:
            return condition.description
        resolved = resolver(value)
        if resolved is None:
            resolved = (
                FILTER_MISSING_PLACE if key in _PLACE_KEYS else FILTER_MISSING_PERSON
            )
        return truncate_description(f"{label}{separator}{resolved}")

    def _make_entry(self, condition: ActiveCondition) -> QWidget:
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        if condition.key in _SOURCE_KEYS:
            text, tooltip = self._source_texts(condition)
        else:
            text = self._display_text(condition)
            tooltip = condition.tooltip or text
        entry = SidebarEntryLabel(text)
        entry.setObjectName("sidebarEntry")
        entry.setToolTip(tooltip)
        key = condition.key
        entry.clicked.connect(lambda _checked=False, k=key: self._on_entry_clicked(k))
        row_layout.addWidget(entry, 1)

        remove = QToolButton()
        remove.setObjectName("sidebarRemove")
        remove.setText("×")
        remove.setToolTip(FILTER_SIDEBAR_REMOVE_TOOLTIP)
        remove.setAccessibleName(FILTER_SIDEBAR_REMOVE_TOOLTIP)
        remove.clicked.connect(lambda _checked=False, k=key: self._on_remove_clicked(k))
        row_layout.addWidget(remove, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _find_current(self, key: str) -> Optional[ActiveCondition]:
        for condition in self._model.active_conditions():
            if condition.key == key:
                return condition
        return None

    def _on_entry_clicked(self, key: str) -> None:
        condition = self._find_current(key)
        if condition is None:
            # Stale entry (Requirement 5.10): drop it, change nothing else.
            self.refresh()
            return
        self.condition_selected.emit(condition.tab, condition.focus_hint)

    def _on_remove_clicked(self, key: str) -> None:
        condition = self._find_current(key)
        if condition is None:
            self.refresh()
            return
        condition.reset()
        self.refresh()
        self.condition_removed.emit()

    def _on_clear_all(self) -> None:
        self._model.reset_all()
        self.refresh()
        self.cleared_all.emit()
