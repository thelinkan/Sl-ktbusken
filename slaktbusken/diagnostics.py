"""Logging, crash hooks and bug-report text.

Qt-free so it can be tested without a display. The Qt side (the error dialog
and the Help menu actions) lives in ``slaktbusken.ui.error_reporting``.

Nothing here runs at import time: ``__main__`` calls the setup functions, so
tests and tools that import the package keep their own logging and hooks.
"""

from __future__ import annotations

import faulthandler
import logging
import logging.handlers
import platform
import sys
import threading
import traceback
from pathlib import Path
from typing import Callable, TextIO
from urllib.parse import quote

from slaktbusken import DISPLAY_VERSION

GITHUB_ISSUES_URL = "https://github.com/thelinkan/Sl-ktbusken/issues"

#: Per-user log folder, next to ``app_settings.json``.
LOG_DIR = Path.home() / ".slaktbusken" / "log"
LOG_FILE_NAME = "slaktbusken.log"
FAULT_LOG_NAME = "faulthandler.log"

_LOG_MAX_BYTES = 512 * 1024
_LOG_BACKUPS = 3
_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_HANDLER_MARK = "_slaktbusken_file_handler"

#: A browser refuses very long URLs; GitHub's limit is about 8 000 characters.
_MAX_URL_LENGTH = 7000

_fault_file: TextIO | None = None


def setup_logging(log_dir: Path = LOG_DIR) -> Path | None:
    """Send log records to a rotating file in *log_dir*.

    Safe to call twice. A windowed (frozen) build has no console, so without
    this a warning or an error is lost.

    Returns:
        The log file, or ``None`` if the folder cannot be written. A missing
        log never stops the application.
    """
    path = log_dir / LOG_FILE_NAME
    root = logging.getLogger()
    if any(getattr(h, _HANDLER_MARK, False) for h in root.handlers):
        return path
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path,
            maxBytes=_LOG_MAX_BYTES,
            backupCount=_LOG_BACKUPS,
            encoding="utf-8",
        )
    except OSError:
        return None
    setattr(handler, _HANDLER_MARK, True)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    root.addHandler(handler)
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)
    logging.getLogger(__name__).info("Släktbusken %s startar.", DISPLAY_VERSION)
    return path


def enable_fault_log(log_dir: Path = LOG_DIR) -> Path | None:
    """Write the Python stack of a hard crash (segfault) to a file.

    ``faulthandler`` needs a real file; a windowed build has no ``stderr``.
    Returns the file, or ``None`` if it cannot be opened.
    """
    global _fault_file
    path = log_dir / FAULT_LOG_NAME
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        _fault_file = open(path, "a", encoding="utf-8")
        faulthandler.enable(_fault_file)
    except (OSError, RuntimeError, ValueError):
        _fault_file = None
        return None
    return path


def install_exception_hooks(report: Callable[[str], None]) -> Callable:
    """Log every uncaught exception and pass its traceback to *report*.

    Replaces ``sys.excepthook`` (which Qt calls for an exception in a slot)
    and ``threading.excepthook``. *report* may be called from any thread. An
    error inside *report* is logged and never raised, so a failing error
    dialog cannot cause a second crash.

    Returns:
        The installed ``sys.excepthook`` function.
    """
    logger = logging.getLogger("slaktbusken.crash")

    def handle(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            logger.critical("Ohanterat fel:\n%s", text)
            report(text)
        except Exception:  # noqa: BLE001 - the hook must never raise
            logger.exception("Felrapporteringen misslyckades.")

    def handle_thread(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is SystemExit:
            return
        handle(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = handle
    threading.excepthook = handle_thread
    return handle


def collect_diagnostics(log_dir: Path = LOG_DIR) -> str:
    """Return version and environment lines for a bug report."""
    qt_version = "okänd"
    pyside_version = "okänd"
    try:
        import PySide6
        from PySide6 import QtCore

        pyside_version = PySide6.__version__
        qt_version = QtCore.qVersion()
    except Exception:  # noqa: BLE001 - diagnostics must not fail
        pass
    return "\n".join(
        [
            f"Släktbusken: {DISPLAY_VERSION}",
            f"Python: {platform.python_version()}",
            f"PySide6: {pyside_version} (Qt {qt_version})",
            f"System: {platform.platform()}",
            f"Installerad som program: {'ja' if getattr(sys, 'frozen', False) else 'nej'}",
            f"Loggmapp: {log_dir}",
        ]
    )


def build_issue_url(
    diagnostics: str, traceback_text: str = "", title: str = ""
) -> str:
    """Return a GitHub "new issue" URL with the report text filled in.

    The traceback is cut from the front until the URL fits what browsers
    accept; the diagnostics and the headings are always kept.
    """
    tail = traceback_text.strip()

    def make(tb: str) -> str:
        parts = [
            "**Vad gjorde du när det hände?**\n\n\n",
            f"**Version och miljö**\n```\n{diagnostics}\n```\n",
        ]
        if tb:
            parts.append(f"\n**Felmeddelande**\n```\n{tb}\n```\n")
        parts.append(
            "\n_Loggfiler finns i loggmappen ovan (Hjälp, Visa loggmapp). "
            "Kontrollera att texten inte innehåller något privat innan du skickar._\n"
        )
        url = f"{GITHUB_ISSUES_URL}/new?body={quote(''.join(parts), safe='')}"
        if title:
            url += f"&title={quote(title, safe='')}"
        return url

    url = make(tail)
    while len(url) > _MAX_URL_LENGTH and tail:
        tail = tail[len(tail) // 4 :] if len(tail) > 40 else ""
        url = make(("[...]\n" + tail) if tail else "")
    return url


def last_line(traceback_text: str) -> str:
    """Return the final line of a traceback (the exception type and message)."""
    lines = [ln for ln in traceback_text.strip().splitlines() if ln.strip()]
    return lines[-1] if lines else ""
