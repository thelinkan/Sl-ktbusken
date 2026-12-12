"""Qt side of error reporting: the crash dialog and the Help menu actions."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QMessageBox, QWidget

from slaktbusken.diagnostics import (
    GITHUB_ISSUES_URL,
    LOG_DIR,
    build_issue_url,
    collect_diagnostics,
    last_line,
)
from slaktbusken import DISPLAY_VERSION

logger = logging.getLogger(__name__)


def open_issue_page(traceback_text: str = "") -> None:
    """Open a new GitHub issue in the browser with version and environment filled in."""
    title = ""
    if traceback_text:
        title = f"Fel i {DISPLAY_VERSION}: {last_line(traceback_text)}"[:120]
    url = build_issue_url(collect_diagnostics(), traceback_text, title)
    QDesktopServices.openUrl(QUrl(url))


def open_issue_list() -> None:
    """Open the list of known issues in the browser."""
    QDesktopServices.openUrl(QUrl(GITHUB_ISSUES_URL))


def copy_diagnostics() -> None:
    """Put the version and environment text on the clipboard."""
    QGuiApplication.clipboard().setText(collect_diagnostics())


def open_log_folder(log_dir: Path = LOG_DIR) -> bool:
    """Open the log folder in the file manager; returns False if it cannot be opened."""
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir)))


def show_error_dialog(parent: QWidget | None, traceback_text: str) -> None:
    """Tell the user about an unexpected error and offer to report it."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle("Oväntat fel")
    box.setText("Ett oväntat fel inträffade i Släktbusken.")
    box.setInformativeText(
        "Programmet kan oftast fortsätta, men spara ditt arbete och starta om "
        "om något verkar fel. Felet har skrivits till loggen. Du hjälper till "
        "att förbättra programmet genom att rapportera det."
    )
    box.setDetailedText(traceback_text)
    report_btn = box.addButton(
        "Rapportera på GitHub", QMessageBox.ButtonRole.ActionRole
    )
    continue_btn = box.addButton("Fortsätt", QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(continue_btn)
    box.exec()
    if box.clickedButton() is report_btn:
        open_issue_page(traceback_text)


class ErrorReporter(QObject):
    """Shows the error dialog on the GUI thread for errors from any thread.

    Create it on the GUI thread. ``report`` may be called from any thread:
    the signal is queued to the GUI thread when the caller is a worker.
    """

    error_reported = Signal(str)

    def __init__(self, parent_window: QWidget | None = None) -> None:
        super().__init__()
        self._parent_window = parent_window
        self._showing = False
        self.error_reported.connect(self._show)

    def set_parent_window(self, window: QWidget | None) -> None:
        """Set the window the error dialog is shown over."""
        self._parent_window = window

    def report(self, traceback_text: str) -> None:
        """Entry point for ``install_exception_hooks``."""
        self.error_reported.emit(traceback_text)

    @Slot(str)
    def _show(self, traceback_text: str) -> None:
        # A second error while the dialog is open is only logged (already done
        # by the hook), so a failing slot cannot stack dialogs.
        if self._showing:
            return
        self._showing = True
        try:
            show_error_dialog(self._parent_window, traceback_text)
        except Exception:  # noqa: BLE001 - never raise from the reporter
            logger.exception("Kunde inte visa felrutan.")
        finally:
            self._showing = False
