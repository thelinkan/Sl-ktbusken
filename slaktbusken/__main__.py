"""Entry point for running Släktbusken as a module: python -m slaktbusken.

Creates the QApplication, instantiates the Application shell,
shows the main window, and runs the event loop.
"""

import logging
import sys
import traceback
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from slaktbusken import __version__
from slaktbusken.app import Application
from slaktbusken.diagnostics import (
    enable_fault_log,
    install_exception_hooks,
    setup_logging,
)
from slaktbusken.ui.error_reporting import ErrorReporter, show_error_dialog


def _get_app_icon() -> QIcon:
    """Load the application icon, handling both normal and frozen (PyInstaller) mode."""
    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).resolve().parent.parent
    icon_path = base / "assets" / "slaktbusken.ico"
    if icon_path.exists():
        return QIcon(str(icon_path))
    return QIcon()


def main() -> None:
    """Launch the Släktbusken genealogy application."""
    # Logging and crash files first, so errors during start-up are recorded.
    setup_logging()
    enable_fault_log()

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("Släktbusken")
    qt_app.setApplicationVersion(__version__)
    qt_app.setOrganizationName("Släktbusken")
    qt_app.setWindowIcon(_get_app_icon())

    # Installed before Application() so a failure while building the window is
    # logged too. The dialog gets its parent once the window exists.
    reporter = ErrorReporter()
    install_exception_hooks(reporter.report)

    try:
        app = Application()
    except Exception:  # noqa: BLE001 - report a failed start-up, then exit
        # The event loop is not running yet, so the reporter's queued dialog
        # would never appear: log the error and show the dialog directly.
        text = traceback.format_exc()
        logging.getLogger(__name__).critical("Start misslyckades:\n%s", text)
        show_error_dialog(None, text)
        sys.exit(1)
    reporter.set_parent_window(app.main_window)
    app.main_window.show()

    sys.exit(qt_app.exec())


if __name__ == "__main__":
    main()
