"""Tests for the Qt side of error reporting."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QUrl

from slaktbusken.ui import error_reporting
from slaktbusken.ui.error_reporting import ErrorReporter


def test_report_from_gui_thread_shows_dialog(qtbot, monkeypatch) -> None:
    shown: list[tuple[object, str]] = []
    monkeypatch.setattr(
        error_reporting, "show_error_dialog", lambda p, t: shown.append((p, t))
    )
    reporter = ErrorReporter()

    reporter.report("tb 1")

    assert shown == [(None, "tb 1")]


def test_report_from_worker_thread_runs_dialog_on_gui_thread(
    qtbot, monkeypatch
) -> None:
    gui_thread = threading.current_thread()
    shown_in: list[threading.Thread] = []
    monkeypatch.setattr(
        error_reporting,
        "show_error_dialog",
        lambda p, t: shown_in.append(threading.current_thread()),
    )
    reporter = ErrorReporter()

    worker = threading.Thread(target=lambda: reporter.report("tb"))
    worker.start()
    worker.join()
    qtbot.waitUntil(lambda: bool(shown_in), timeout=2000)

    assert shown_in == [gui_thread]


def test_second_error_while_dialog_is_open_is_not_stacked(
    qtbot, monkeypatch
) -> None:
    shown: list[str] = []
    reporter = ErrorReporter()

    def dialog(parent, text) -> None:
        shown.append(text)
        reporter.report("nested")  # a slot failing inside the open dialog

    monkeypatch.setattr(error_reporting, "show_error_dialog", dialog)

    reporter.report("first")

    assert shown == ["first"]


def test_failing_dialog_does_not_raise_and_allows_next_report(
    qtbot, monkeypatch
) -> None:
    calls: list[str] = []

    def dialog(parent, text) -> None:
        calls.append(text)
        if len(calls) == 1:
            raise RuntimeError("dialog failed")

    monkeypatch.setattr(error_reporting, "show_error_dialog", dialog)
    reporter = ErrorReporter()

    reporter.report("a")
    reporter.report("b")

    assert calls == ["a", "b"]


def test_open_issue_page_opens_prefilled_url(monkeypatch) -> None:
    opened: list[QUrl] = []
    monkeypatch.setattr(
        error_reporting.QDesktopServices, "openUrl", lambda url: opened.append(url)
    )

    error_reporting.open_issue_page(
        "Traceback (most recent call last):\nValueError: x"
    )

    assert len(opened) == 1
    url = opened[0].toString()
    assert url.startswith("https://github.com/thelinkan/Sl-ktbusken/issues/new?")
    assert "ValueError" in url


def test_open_log_folder_creates_and_opens(tmp_path, monkeypatch) -> None:
    opened: list[QUrl] = []
    monkeypatch.setattr(
        error_reporting.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url) or True,
    )
    target = tmp_path / "log"

    assert error_reporting.open_log_folder(target) is True
    assert target.is_dir()
    assert Path(opened[0].toLocalFile()) == target
