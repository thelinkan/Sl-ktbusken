"""Dialog för att läsa och redigera en längre anteckning."""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)


class NoteEditDialog(QDialog):
    """Shows a whole note in a multi-line field, where it can be read and edited.

    The note table of a citation only has room for one short line. This dialog
    shows the full text with its line breaks and returns the edited text.

    Args:
        title: Window title.
        text: The current note.
        heading: Optional line above the field, for example the source's title.
        parent: Optional parent widget.
        max_length: Longest allowed note. When set, the length is shown and
            "Spara" is disabled while the note is longer.
    """

    def __init__(
        self,
        title: str,
        text: str,
        heading: str = "",
        parent: Optional[QWidget] = None,
        max_length: Optional[int] = None,
    ) -> None:
        super().__init__(parent)
        self._max_length = max_length
        self.setWindowTitle(title)
        self.setMinimumSize(520, 320)
        self.resize(620, 400)

        layout = QVBoxLayout(self)
        if heading:
            label = QLabel(heading, self)
            label.setWordWrap(True)
            layout.addWidget(label)

        self._edit = QPlainTextEdit(self)
        self._edit.setPlainText(text)
        self._edit.moveCursor(self._edit.textCursor().MoveOperation.End)
        layout.addWidget(self._edit, 1)

        self._counter = QLabel(self)
        self._counter.setVisible(max_length is not None)
        layout.addWidget(self._counter)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        self._save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self._save_button.setText("Spara")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Avbryt")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._edit.textChanged.connect(self._update_counter)
        self._update_counter()

    def _update_counter(self) -> None:
        """Show how long the note is and block saving a note that is too long."""
        if self._max_length is None:
            return
        length = len(self.text)
        too_long = length > self._max_length
        self._counter.setText(f"{length} av högst {self._max_length} tecken")
        self._counter.setStyleSheet("color: red;" if too_long else "")
        self._save_button.setEnabled(not too_long)

    @property
    def text(self) -> str:
        """The note as edited, without leading and trailing blank space."""
        return self._edit.toPlainText().strip()
