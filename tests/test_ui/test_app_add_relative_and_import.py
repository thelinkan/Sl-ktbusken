"""Tests for the add-relative guard and the GEDCOM import entry checks.

``find_add_relative_problem`` is pure. ``Application.import_gedcom`` is called
on a mock ``self`` with the Qt dialogs patched, so no Qt event loop is needed.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from slaktbusken import app as app_module
from slaktbusken.app import (
    MSG_ADD_RELATIVE_FAMILY_MISSING,
    MSG_ADD_RELATIVE_NO_TARGET,
    MSG_IMPORT_NO_PROJECT,
    Application,
    find_add_relative_problem,
)
from slaktbusken.model.family import Family


def _families(*ids: str) -> list[Family]:
    return [Family(id=i, partners=[], children=[]) for i in ids]


class TestFindAddRelativeProblem:
    """Tests for find_add_relative_problem."""

    @pytest.mark.parametrize("role", ["father", "mother", "child"])
    def test_missing_family_is_refused(self, role: str) -> None:
        problem = find_add_relative_problem(_families("F1"), role, "F9", "P1")
        assert problem == MSG_ADD_RELATIVE_FAMILY_MISSING.format(family_id="F9")

    def test_missing_family_is_refused_without_any_families(self) -> None:
        assert find_add_relative_problem([], "child", "F1", "P1") is not None

    @pytest.mark.parametrize("role", ["father", "mother", "child"])
    def test_existing_family_is_accepted(self, role: str) -> None:
        assert find_add_relative_problem(_families("F1", "F2"), role, "F2", "") is None

    @pytest.mark.parametrize("role", ["child", "partner"])
    def test_child_and_partner_need_an_active_person(self, role: str) -> None:
        problem = find_add_relative_problem(_families("F1"), role, "", "")
        assert problem == MSG_ADD_RELATIVE_NO_TARGET

    @pytest.mark.parametrize("role", ["child", "partner"])
    def test_child_and_partner_with_active_person_are_accepted(self, role: str) -> None:
        assert find_add_relative_problem([], role, "", "P1") is None

    @pytest.mark.parametrize("role", ["father", "mother"])
    def test_parent_without_active_person_still_allowed(self, role: str) -> None:
        """A standalone parent family is created, as before."""
        assert find_add_relative_problem([], role, "", "") is None


@pytest.fixture
def qt_stubs(monkeypatch):
    """Replace the Qt dialogs used by import_gedcom."""
    box = MagicMock()
    file_dialog = MagicMock()
    processor = MagicMock()
    monkeypatch.setattr(app_module, "QMessageBox", box)
    monkeypatch.setattr(app_module, "QFileDialog", file_dialog)
    monkeypatch.setattr(app_module.QApplication, "processEvents", processor)
    return SimpleNamespace(box=box, file_dialog=file_dialog)


def _fake_app(project_path, data) -> MagicMock:
    fake = MagicMock()
    fake.project_service.import_save_unfinished = False
    fake.project_service.active_edit_session = None
    fake.project_service.project_path = project_path
    fake.project_service.data = data
    return fake


class TestImportGedcomEntry:
    """Tests for the checks at the start of Application.import_gedcom."""

    def test_no_project_shows_message_before_file_dialog(self, qt_stubs) -> None:
        fake = _fake_app(None, None)

        Application.import_gedcom(fake)

        qt_stubs.box.information.assert_called_once()
        assert qt_stubs.box.information.call_args.args[2] == MSG_IMPORT_NO_PROJECT
        qt_stubs.file_dialog.getOpenFileName.assert_not_called()
        fake.import_service.run.assert_not_called()

    def test_cancelled_file_dialog_does_not_import(self, qt_stubs, tmp_path) -> None:
        fake = _fake_app(tmp_path / "p.json.gz", object())
        qt_stubs.file_dialog.getOpenFileName.return_value = ("", "")

        Application.import_gedcom(fake)

        fake.import_service.run.assert_not_called()


class TestImportGedcomUsesAdoptedData:
    """The import replaces the data object; later steps must use the new one."""

    def test_main_person_prompt_uses_data_after_import(
        self, qt_stubs, tmp_path
    ) -> None:
        old = SimpleNamespace(
            project=SimpleNamespace(main_person_id="P_OLD"), persons=[]
        )
        new = SimpleNamespace(
            project=SimpleNamespace(main_person_id=None), persons=["p"]
        )
        fake = _fake_app(tmp_path / "p.json.gz", old)
        qt_stubs.file_dialog.getOpenFileName.return_value = (
            str(tmp_path / "in.ged"),
            "",
        )

        def run(data, gedcom_path, folder, service):
            assert data is old
            service.data = new  # adopt_working_copy replaces the data object
            return SimpleNamespace(warnings=[])

        fake.import_service.run.side_effect = run
        fake.import_service.format_result.return_value = "ok"
        fake._write_import_log.return_value = None

        Application.import_gedcom(fake)

        fake._prompt_select_main_person.assert_called_once_with(new)

    def test_no_prompt_when_adopted_data_has_main_person(
        self, qt_stubs, tmp_path
    ) -> None:
        old = SimpleNamespace(
            project=SimpleNamespace(main_person_id=None), persons=["p"]
        )
        new = SimpleNamespace(
            project=SimpleNamespace(main_person_id="P1"), persons=["p"]
        )
        fake = _fake_app(tmp_path / "p.json.gz", old)
        qt_stubs.file_dialog.getOpenFileName.return_value = (
            str(tmp_path / "in.ged"),
            "",
        )

        def run(data, gedcom_path, folder, service):
            service.data = new
            return SimpleNamespace(warnings=[])

        fake.import_service.run.side_effect = run
        fake.import_service.format_result.return_value = "ok"
        fake._write_import_log.return_value = None

        Application.import_gedcom(fake)

        fake._prompt_select_main_person.assert_not_called()
