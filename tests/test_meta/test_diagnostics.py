"""Tests for the version constants, logging setup, exception hooks and bug-report URL."""

from __future__ import annotations

import logging
import re
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

import slaktbusken
from slaktbusken import diagnostics
from slaktbusken.diagnostics import (
    GITHUB_ISSUES_URL,
    build_issue_url,
    collect_diagnostics,
    install_exception_hooks,
    last_line,
    setup_logging,
)

ROOT = Path(__file__).resolve().parents[2]


class TestVersion:
    def test_version_is_semantic(self) -> None:
        assert re.fullmatch(r"\d+\.\d+\.\d+", slaktbusken.__version__)

    def test_display_version_includes_stage(self) -> None:
        assert slaktbusken.DISPLAY_VERSION == (
            f"{slaktbusken.__version__} {slaktbusken.RELEASE_STAGE}".strip()
        )

    def test_windows_version_file_matches(self) -> None:
        text = (ROOT / "assets" / "version_info.txt").read_text(encoding="utf-8")
        major, minor, patch = slaktbusken.__version__.split(".")
        assert f"filevers=({major}, {minor}, {patch}, 0)" in text
        assert f"prodvers=({major}, {minor}, {patch}, 0)" in text
        assert f"'FileVersion', '{slaktbusken.__version__}.0'" in text
        assert f"'ProductVersion', '{slaktbusken.DISPLAY_VERSION}'" in text

    def test_pyproject_reads_version_from_package(self) -> None:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        assert 'dynamic = ["version"]' in text
        assert 'attr = "slaktbusken.__version__"' in text

    def test_readme_names_current_version(self) -> None:
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        assert f"version {slaktbusken.__version__} " in text


@pytest.fixture
def clean_root_logger():
    """Remove file handlers added by a test and restore the level."""
    root = logging.getLogger()
    before_handlers = list(root.handlers)
    before_level = root.level
    yield root
    for handler in list(root.handlers):
        if handler not in before_handlers:
            handler.close()
            root.removeHandler(handler)
    root.setLevel(before_level)


class TestSetupLogging:
    def test_writes_records_to_the_log_file(
        self, tmp_path: Path, clean_root_logger
    ) -> None:
        path = setup_logging(tmp_path / "log")
        logging.getLogger("slaktbusken.test").warning("hej från testet")
        for handler in clean_root_logger.handlers:
            handler.flush()

        assert path == tmp_path / "log" / diagnostics.LOG_FILE_NAME
        content = path.read_text(encoding="utf-8")
        assert "hej från testet" in content
        assert slaktbusken.DISPLAY_VERSION in content

    def test_second_call_adds_no_second_handler(
        self, tmp_path: Path, clean_root_logger
    ) -> None:
        setup_logging(tmp_path / "log")
        count = len(clean_root_logger.handlers)
        setup_logging(tmp_path / "log")
        assert len(clean_root_logger.handlers) == count

    def test_unwritable_folder_returns_none(
        self, tmp_path: Path, clean_root_logger
    ) -> None:
        blocker = tmp_path / "file"
        blocker.write_text("x")
        assert setup_logging(blocker / "log") is None


@pytest.fixture
def restore_hooks():
    excepthook = sys.excepthook
    thread_hook = threading.excepthook
    yield
    sys.excepthook = excepthook
    threading.excepthook = thread_hook


def _raise_and_capture() -> tuple:
    try:
        raise ValueError("fel i test")
    except ValueError:
        return sys.exc_info()


class TestExceptionHooks:
    def test_uncaught_exception_is_reported_and_logged(
        self, restore_hooks, caplog
    ) -> None:
        reported: list[str] = []
        handler = install_exception_hooks(reported.append)

        with caplog.at_level(logging.CRITICAL, logger="slaktbusken.crash"):
            handler(*_raise_and_capture())

        assert sys.excepthook is handler
        assert len(reported) == 1
        assert "ValueError: fel i test" in reported[0]
        assert "fel i test" in caplog.text

    def test_keyboard_interrupt_is_not_reported(self, restore_hooks) -> None:
        reported: list[str] = []
        handler = install_exception_hooks(reported.append)
        try:
            raise KeyboardInterrupt
        except KeyboardInterrupt:
            handler(*sys.exc_info())
        assert reported == []

    def test_failing_report_does_not_raise(self, restore_hooks) -> None:
        def broken(_text: str) -> None:
            raise RuntimeError("dialogen kraschade")

        handler = install_exception_hooks(broken)
        handler(*_raise_and_capture())  # must not raise

    def test_thread_exception_is_reported(self, restore_hooks) -> None:
        reported: list[str] = []
        install_exception_hooks(reported.append)

        def work() -> None:
            raise ValueError("fel i tråd")

        thread = threading.Thread(target=work)
        thread.start()
        thread.join()

        assert len(reported) == 1
        assert "fel i tråd" in reported[0]


class TestDiagnosticsText:
    def test_contains_version_and_environment(self, tmp_path: Path) -> None:
        text = collect_diagnostics(tmp_path)
        assert f"Släktbusken: {slaktbusken.DISPLAY_VERSION}" in text
        assert "Python:" in text
        assert "PySide6:" in text
        assert "System:" in text
        assert str(tmp_path) in text

    def test_last_line(self) -> None:
        text = "Traceback (most recent call last):\n  File x\nValueError: a\n"
        assert last_line(text) == "ValueError: a"
        assert last_line("") == ""


class TestBuildIssueUrl:
    def test_points_to_new_issue_with_body_and_title(self) -> None:
        url = build_issue_url("Släktbusken: 0.4.0 beta", "TB", "Fel åäö")
        parsed = urlparse(url)
        query = parse_qs(parsed.query)

        assert url.startswith(f"{GITHUB_ISSUES_URL}/new?")
        assert "Släktbusken: 0.4.0 beta" in query["body"][0]
        assert "TB" in query["body"][0]
        assert query["title"] == ["Fel åäö"]

    def test_without_title_or_traceback(self) -> None:
        query = parse_qs(urlparse(build_issue_url("diag")).query)
        assert "title" not in query
        assert "Felmeddelande" not in query["body"][0]

    def test_long_traceback_is_cut_to_fit_and_keeps_diagnostics(self) -> None:
        long_tb = "\n".join(f"  File \"x{i}.py\", line {i}, in åäö" for i in range(2000))
        url = build_issue_url("Släktbusken: 0.4.0 beta", long_tb + "\nValueError: slut")

        assert len(url) <= diagnostics._MAX_URL_LENGTH
        body = parse_qs(urlparse(url).query)["body"][0]
        assert "Släktbusken: 0.4.0 beta" in body
        assert "ValueError: slut" in body  # the end of a traceback is kept
