"""Notes in the residence (Boende) editor: one for the whole Boende, and the full page note."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QGroupBox, QMessageBox

from slaktbusken.model.event import SourceRef
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.model.residence import Endpoint, Observation, ResidenceFact
from slaktbusken.model.source import Source
from slaktbusken.persistence.serialization import deserialize, serialize
from slaktbusken.ui.dialogs.note_edit_dialog import NoteEditDialog
from slaktbusken.ui.editors.residence_editor import ResidenceEditor

LONG_NOTE = "Första raden i sidanteckningen.\n" + "Mer text som inte ryms i cellen. " * 8 + "\nSista raden."


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _observation(note: str, year: str = "1871", source_id: str = "s1") -> Observation:
    return Observation(
        source_ref=SourceRef(source_id=source_id, quality="primary"),
        observed_from=year,
        observed_to=year,
        page_note=note,
    )


@pytest.fixture
def project() -> ProjectData:
    return ProjectData(
        project=ProjectMetadata(title="T"),
        persons=[Person(id="p1", sex="M", names=[Name(type="birth", given="A", surname="B")])],
        places=[Place(id="pl1", type="socken", name="Ljusdal")],
        sources=[
            Source(id="s1", provider="AD", source_type="church_book", title="Ljusdal AI:20b"),
            Source(id="s2", provider="AD", source_type="church_book", title="Ljusdal AI:21"),
        ],
    )


def _fact(project: ProjectData, notes: str = "", observations=None) -> ResidenceFact:
    fact = ResidenceFact(
        id="r1", person_id="p1", place_id="pl1",
        start=Endpoint(earliest="1871", latest="1871"),
        notes=notes,
        observations=observations if observations is not None else [_observation("kort")],
    )
    project.residences.append(fact)
    return fact


def _editor(project: ProjectData, **kwargs) -> ResidenceEditor:
    return ResidenceEditor(project, residence=_fact(project, **kwargs), person_id="p1")


# ---------------------------------------------------------------------------
# A note for the whole Boende
# ---------------------------------------------------------------------------


class TestResidenceNoteField:
    def test_field_is_labelled(self, project) -> None:
        editor = _editor(project)
        assert "Anteckning om boendet" in [g.title() for g in editor.findChildren(QGroupBox)]

    def test_existing_note_is_shown(self, project) -> None:
        editor = _editor(project, notes="Rad ett\nRad två")
        assert editor._notes_edit.toPlainText() == "Rad ett\nRad två"

    def test_new_residence_starts_with_an_empty_note(self, project) -> None:
        editor = ResidenceEditor(project, person_id="p1")
        assert editor._notes_edit.toPlainText() == ""
        assert editor.build_fact_from_fields().notes == ""

    def test_note_is_part_of_the_built_fact(self, project) -> None:
        editor = _editor(project, notes="Gammal")
        editor._notes_edit.setPlainText("  Ny anteckning\nrad två  ")
        assert editor.build_fact_from_fields().notes == "Ny anteckning\nrad två"

    def test_note_on_a_new_residence_is_kept(self, project) -> None:
        editor = ResidenceEditor(project, person_id="p1")
        editor._notes_edit.setPlainText("Ny")
        assert editor.build_fact_from_fields().notes == "Ny"

    def test_save_with_warnings_stores_the_note(self, project) -> None:
        editor = _editor(project, notes="Gammal")
        editor._notes_edit.setPlainText("Sparad anteckning")
        assert editor.save_with_warnings() is True
        assert project.residences[0].notes == "Sparad anteckning"

    def test_note_can_be_cleared(self, project) -> None:
        editor = _editor(project, notes="Ska bort")
        editor._notes_edit.clear()
        editor.save_with_warnings()
        assert project.residences[0].notes == ""

    def test_too_long_note_is_refused_with_a_message_and_kept_as_typed(self, project) -> None:
        editor = _editor(project)
        editor._notes_edit.setPlainText("x" * 5001)
        assert editor.validate_notes() is False
        assert not editor._notes_error_label.isHidden()
        assert "5000" in editor._notes_error_label.text()
        assert editor.save_with_warnings() is False
        assert project.residences[0].notes == ""          # nothing was stored
        assert len(editor._notes_edit.toPlainText()) == 5001

    def test_note_at_the_limit_is_accepted(self, project) -> None:
        editor = _editor(project)
        editor._notes_edit.setPlainText("x" * 5000)
        assert editor.validate_notes() is True
        assert editor._notes_error_label.isHidden()

    def test_other_actions_keep_the_typed_note(self, project) -> None:
        # Actions build their staging copy from the fields, so an unsaved note
        # must be in it.
        editor = _editor(project)
        editor._notes_edit.setPlainText("Ännu inte sparad")
        assert editor.build_fact_from_fields().notes == "Ännu inte sparad"

    def test_note_survives_save_and_load_of_the_project(self, project) -> None:
        project.residences.append(
            ResidenceFact(id="r9", person_id="p1", place_id="pl1", notes="Anteckning\nmed rad två")
        )
        loaded = deserialize(serialize(project))
        assert loaded.residences[0].notes == "Anteckning\nmed rad två"


# ---------------------------------------------------------------------------
# The whole page note of a källhänvisning
# ---------------------------------------------------------------------------


class TestPageNoteViewAndEdit:
    def test_cell_shows_one_line_and_the_tooltip_the_whole_note(self, project) -> None:
        editor = _editor(project, observations=[_observation(LONG_NOTE)])
        item = editor._observations_table.item(0, 2)
        assert "\n" not in item.text()
        assert item.toolTip() == LONG_NOTE

    def test_long_note_does_not_widen_the_table(self, project) -> None:
        from PySide6.QtWidgets import QHeaderView

        editor = _editor(project, observations=[_observation("x" * 900)])
        header = editor._observations_table.horizontalHeader()
        assert header.sectionResizeMode(2) == QHeaderView.ResizeMode.Interactive
        assert header.sectionSize(2) == 240

    def test_button_is_enabled_only_with_a_selected_row(self, project) -> None:
        editor = _editor(project)
        assert editor._btn_edit_page_note.text() == "Redigera anteckning"
        assert not editor._btn_edit_page_note.isEnabled()
        editor._observations_table.selectRow(0)
        assert editor._btn_edit_page_note.isEnabled()

    def test_dialog_shows_the_whole_note_and_saving_stores_the_edit(self, project) -> None:
        editor = _editor(project, observations=[_observation(LONG_NOTE)])
        editor._observations_table.selectRow(0)
        seen: dict[str, object] = {}

        def fake_exec(dialog: NoteEditDialog) -> int:
            seen["shown"] = dialog._edit.toPlainText()
            seen["max"] = dialog._max_length
            dialog._edit.setPlainText("Ny sidanteckning\nrad två")
            return QDialog.DialogCode.Accepted

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._btn_edit_page_note.click()

        assert seen["shown"] == LONG_NOTE
        assert seen["max"] == 1000
        assert project.residences[0].observations[0].page_note == "Ny sidanteckning\nrad två"
        assert editor._observations_table.item(0, 2).text() == "Ny sidanteckning rad två"
        assert editor._observations_table.currentRow() == 0

    def test_cancelling_keeps_the_note(self, project) -> None:
        editor = _editor(project, observations=[_observation("Orörd")])
        editor._observations_table.selectRow(0)

        def fake_exec(dialog: NoteEditDialog) -> int:
            dialog._edit.setPlainText("Borde inte sparas")
            return QDialog.DialogCode.Rejected

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._on_edit_page_note()
        assert project.residences[0].observations[0].page_note == "Orörd"

    def test_the_right_observation_is_edited_when_rows_are_sorted_by_period(self, project) -> None:
        # Stored out of order: the table sorts by period.
        observations = [
            _observation("sent", "1890", "s2"),
            _observation("tidigt", "1850", "s1"),
            _observation("mitt", "1871", "s1"),
        ]
        editor = _editor(project, observations=observations)
        assert [editor._observations_table.item(r, 2).text() for r in range(3)] == [
            "tidigt", "mitt", "sent",
        ]
        editor._observations_table.selectRow(1)

        def fake_exec(dialog: NoteEditDialog) -> int:
            dialog._edit.setPlainText("mitt, ändrad")
            return QDialog.DialogCode.Accepted

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._on_edit_page_note()
        notes = {o.observed_from: o.page_note for o in project.residences[0].observations}
        assert notes == {"1890": "sent", "1850": "tidigt", "1871": "mitt, ändrad"}

    def test_other_observation_data_is_unchanged(self, project) -> None:
        editor = _editor(project, observations=[_observation("a")])
        before = project.residences[0].observations[0]
        editor._observations_table.selectRow(0)

        def fake_exec(dialog: NoteEditDialog) -> int:
            dialog._edit.setPlainText("b")
            return QDialog.DialogCode.Accepted

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._on_edit_page_note()
        after = project.residences[0].observations[0]
        assert (after.source_ref, after.observed_from, after.observed_to) == (
            before.source_ref, before.observed_from, before.observed_to,
        )
        assert after.page_note == "b"

    def test_typed_fields_are_not_lost_when_a_page_note_is_edited(self, project) -> None:
        editor = _editor(project, observations=[_observation("a")])
        editor._role_edit.setText("husbonde")
        editor._notes_edit.setPlainText("Ännu inte sparad")
        editor._observations_table.selectRow(0)

        def fake_exec(dialog: NoteEditDialog) -> int:
            dialog._edit.setPlainText("b")
            return QDialog.DialogCode.Accepted

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._on_edit_page_note()
        assert editor._role_edit.text() == "husbonde"
        assert editor._notes_edit.toPlainText() == "Ännu inte sparad"

    def test_double_clicking_the_note_cell_opens_the_dialog(self, project) -> None:
        editor = _editor(project)
        with patch.object(NoteEditDialog, "exec", return_value=QDialog.DialogCode.Rejected) as opened:
            editor._observations_table.cellDoubleClicked.emit(0, 2)
        opened.assert_called_once()

    def test_double_clicking_another_cell_does_not(self, project) -> None:
        editor = _editor(project)
        with patch.object(NoteEditDialog, "exec", return_value=QDialog.DialogCode.Rejected) as opened:
            editor._observations_table.cellDoubleClicked.emit(0, 0)
            editor._observations_table.cellDoubleClicked.emit(0, 1)
        opened.assert_not_called()

    def test_without_a_selection_the_button_handler_explains(self, project) -> None:
        editor = _editor(project)
        editor._observations_table.setCurrentCell(-1, -1)
        with patch.object(QMessageBox, "information") as info:
            editor._on_edit_page_note()
        info.assert_called_once()

    def test_new_residence_has_nothing_to_edit(self, project) -> None:
        editor = ResidenceEditor(project, person_id="p1")
        with patch.object(NoteEditDialog, "exec") as opened:
            editor._edit_page_note(0)
        opened.assert_not_called()


class TestDialogLimit:
    def test_save_is_disabled_while_the_note_is_too_long(self) -> None:
        dialog = NoteEditDialog("T", "", max_length=10)
        assert dialog._save_button.isEnabled()
        dialog._edit.setPlainText("x" * 11)
        assert not dialog._save_button.isEnabled()
        assert "11 av högst 10" in dialog._counter.text()
        dialog._edit.setPlainText("x" * 10)
        assert dialog._save_button.isEnabled()

    def test_no_counter_without_a_limit(self) -> None:
        dialog = NoteEditDialog("T", "hej")
        assert dialog._counter.isHidden()
        assert dialog._save_button.isEnabled()
