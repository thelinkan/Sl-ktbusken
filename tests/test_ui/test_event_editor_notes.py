"""Notes in the event editor: one for the whole event, and the full text of a citation's note."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from slaktbusken.model.event import Event, Participant, SourceRef
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData
from slaktbusken.model.source import Source
from slaktbusken.persistence.serialization import deserialize, serialize
from slaktbusken.ui.dialogs.note_edit_dialog import NoteEditDialog
from slaktbusken.ui.editors.event_assembler import (
    EventFormState,
    assemble_event,
)
from slaktbusken.ui.editors.event_editor import EventEditor

LONG_NOTE = (
    "Första raden i anteckningen om källhänvisningen.\n"
    "Andra raden, med mer text som inte ryms i en tabellcell. " * 3
    + "\nSista raden."
)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def project() -> ProjectData:
    data = ProjectData()
    data.persons.append(
        Person(id="p1", sex="male", names=[Name(type="birth", given="Erik", surname="S")])
    )
    data.sources.append(
        Source(id="src1", provider="Arkiv Digital", source_type="church_book", title="Husförhörslängd Ljusdal")
    )
    return data


def _event(**extra) -> Event:
    return Event(
        id="evt1", type="birth",
        participants=[Participant(person_id="p1", role="född")],
        **extra,
    )


def _with_source_note(project: ProjectData, note: str) -> EventEditor:
    event = _event(source_refs=[SourceRef(source_id="src1", quality="primary", note=note)])
    project.events.append(event)
    return EventEditor(project, event=event)


# ---------------------------------------------------------------------------
# The model and the file
# ---------------------------------------------------------------------------


class TestEventNotesInTheModel:
    def test_default_is_empty(self) -> None:
        assert _event().notes == ""

    def test_empty_notes_are_not_written_to_the_file(self) -> None:
        data = ProjectData(events=[_event()])
        assert '"notes"' not in serialize(data)

    def test_notes_survive_save_and_load(self) -> None:
        data = ProjectData(events=[_event(notes="Dopet hölls hemma.\nFaddrar: två.")])
        loaded = deserialize(serialize(data))
        assert loaded.events[0].notes == "Dopet hölls hemma.\nFaddrar: två."

    def test_a_file_without_the_field_loads_with_empty_notes(self) -> None:
        loaded = deserialize(serialize(ProjectData(events=[_event()])))
        assert loaded.events[0].notes == ""


class TestAssemblerKeepsOrSetsNotes:
    def test_form_notes_are_stored(self) -> None:
        form = EventFormState(type="birth", notes="En anteckning")
        assert assemble_event(None, form, {}).notes == "En anteckning"

    def test_form_without_notes_leaves_the_note_alone(self) -> None:
        base = _event(notes="Behålls")
        form = EventFormState(type="birth", participants=base.participants)
        assert form.notes is None
        assert assemble_event(base, form, {}).notes == "Behålls"

    def test_empty_form_notes_clear_the_note(self) -> None:
        base = _event(notes="Tas bort")
        form = EventFormState(type="birth", participants=base.participants, notes="")
        assert assemble_event(base, form, {}).notes == ""


# ---------------------------------------------------------------------------
# A note for the whole event
# ---------------------------------------------------------------------------


class TestEventNoteField:
    def test_field_is_labelled_and_sits_above_the_source_references(self, project) -> None:
        editor = EventEditor(project, subject_person_id="p1")
        editor.resize(800, 700)
        editor.show()
        QApplication.processEvents()
        assert editor._event_notes_group.title() == "Anteckning om händelsen"
        group_y = editor._event_notes_group.mapTo(editor, editor._event_notes_group.rect().topLeft()).y()
        sources_y = editor._ui.sources_group.mapTo(editor, editor._ui.sources_group.rect().topLeft()).y()
        assert group_y < sources_y
        assert editor._scroll_area.widget().isAncestorOf(editor._event_notes_group)

    def test_a_new_event_starts_with_an_empty_note(self, project) -> None:
        editor = EventEditor(project, subject_person_id="p1")
        assert editor._event_notes_edit.toPlainText() == ""

    def test_existing_note_is_shown(self, project) -> None:
        editor = EventEditor(project, event=_event(notes="Rad ett\nRad två"))
        assert editor._event_notes_edit.toPlainText() == "Rad ett\nRad två"

    def test_note_is_saved_with_the_event(self, project) -> None:
        project.events.append(_event())
        editor = EventEditor(project, event=project.events[0])
        editor._event_notes_edit.setPlainText("  Dopet hölls hemma.\nFaddrar: två.  ")
        editor._on_save()
        assert editor.saved_event is not None
        assert editor.saved_event.notes == "Dopet hölls hemma.\nFaddrar: två."

    def test_note_can_be_cleared(self, project) -> None:
        project.events.append(_event(notes="Ska bort"))
        editor = EventEditor(project, event=project.events[0])
        editor._event_notes_edit.clear()
        editor._on_save()
        assert editor.saved_event is not None
        assert editor.saved_event.notes == ""

    def test_the_notes_of_the_sources_are_not_touched(self, project) -> None:
        editor = _with_source_note(project, "Om källan")
        editor._event_notes_edit.setPlainText("Om händelsen")
        editor._on_save()
        saved = editor.saved_event
        assert saved is not None
        assert saved.notes == "Om händelsen"
        assert saved.source_refs[0].note == "Om källan"


# ---------------------------------------------------------------------------
# The whole note of a källhänvisning
# ---------------------------------------------------------------------------


class TestSourceNoteViewAndEdit:
    def test_the_whole_note_is_kept_and_shown_in_the_tooltip(self, project) -> None:
        editor = _with_source_note(project, LONG_NOTE)
        item = editor._ui.sources_table.item(0, 2)
        assert editor._row_note(0) == LONG_NOTE
        assert item.toolTip() == LONG_NOTE
        assert "\n" not in item.text()          # one line in the cell

    def test_a_note_with_line_breaks_is_saved_unchanged(self, project) -> None:
        editor = _with_source_note(project, LONG_NOTE)
        assert editor._collect_source_refs()[0].note == LONG_NOTE

    def test_short_note_shows_as_before(self, project) -> None:
        editor = _with_source_note(project, "Sidan 12")
        assert editor._ui.sources_table.item(0, 2).text() == "Sidan 12"

    def test_button_is_enabled_only_with_a_selected_row(self, project) -> None:
        editor = _with_source_note(project, "x")
        assert editor._edit_source_note_button.text() == "Redigera anteckning"
        assert not editor._edit_source_note_button.isEnabled()
        editor._ui.sources_table.selectRow(0)
        assert editor._edit_source_note_button.isEnabled()
        editor._ui.sources_table.clearSelection()
        assert not editor._edit_source_note_button.isEnabled()

    def test_dialog_shows_the_whole_note_and_saving_stores_the_edit(self, project) -> None:
        editor = _with_source_note(project, LONG_NOTE)
        editor._ui.sources_table.selectRow(0)
        seen: dict[str, str] = {}

        def fake_exec(dialog: NoteEditDialog) -> int:
            seen["shown"] = dialog._edit.toPlainText()
            dialog._edit.setPlainText("Ny anteckning\nmed två rader")
            return QDialog.DialogCode.Accepted

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._edit_source_note_button.click()
        assert seen["shown"] == LONG_NOTE
        assert editor._row_note(0) == "Ny anteckning\nmed två rader"
        assert editor._ui.sources_table.item(0, 2).text() == "Ny anteckning med två rader"
        assert editor._collect_source_refs()[0].note == "Ny anteckning\nmed två rader"

    def test_cancelling_the_dialog_keeps_the_note(self, project) -> None:
        editor = _with_source_note(project, "Orörd")
        editor._ui.sources_table.selectRow(0)

        def fake_exec(dialog: NoteEditDialog) -> int:
            dialog._edit.setPlainText("Borde inte sparas")
            return QDialog.DialogCode.Rejected

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._edit_source_note_button.click()
        assert editor._row_note(0) == "Orörd"

    def test_the_note_can_be_emptied(self, project) -> None:
        editor = _with_source_note(project, "Ta bort mig")
        editor._ui.sources_table.selectRow(0)

        def fake_exec(dialog: NoteEditDialog) -> int:
            dialog._edit.clear()
            return QDialog.DialogCode.Accepted

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._on_edit_source_note()
        assert editor._collect_source_refs()[0].note == ""

    def test_double_clicking_the_note_cell_opens_the_dialog(self, project) -> None:
        editor = _with_source_note(project, "Dubbelklicka")
        with patch.object(NoteEditDialog, "exec", return_value=QDialog.DialogCode.Rejected) as opened:
            editor._ui.sources_table.cellDoubleClicked.emit(0, 2)
        opened.assert_called_once()

    def test_double_clicking_another_cell_does_not(self, project) -> None:
        editor = _with_source_note(project, "x")
        with patch.object(NoteEditDialog, "exec", return_value=QDialog.DialogCode.Rejected) as opened:
            editor._ui.sources_table.cellDoubleClicked.emit(0, 0)
            editor._ui.sources_table.cellDoubleClicked.emit(0, 1)
        opened.assert_not_called()

    def test_without_a_selection_the_button_handler_explains(self, project) -> None:
        editor = _with_source_note(project, "x")
        editor._on_edit_source_note()
        assert "Välj en källhänvisning" in editor._ui.status_label.text()

    def test_edited_note_is_saved_with_the_event(self, project) -> None:
        editor = _with_source_note(project, "Gammal")
        editor._ui.sources_table.selectRow(0)

        def fake_exec(dialog: NoteEditDialog) -> int:
            dialog._edit.setPlainText(LONG_NOTE)
            return QDialog.DialogCode.Accepted

        with patch.object(NoteEditDialog, "exec", fake_exec):
            editor._on_edit_source_note()
        editor._on_save()
        assert editor.saved_event is not None
        assert editor.saved_event.source_refs[0].note == LONG_NOTE.strip()

    def test_a_note_added_with_the_quick_field_is_viewable_too(self, project) -> None:
        editor = EventEditor(project, event=_event())
        editor._ui.source_combo.setCurrentIndex(editor._ui.source_combo.findData("src1"))
        editor._ui.source_note_input.setText("Snabbanteckning")
        editor._on_add_source()
        assert editor._row_note(0) == "Snabbanteckning"
        assert editor._ui.sources_table.item(0, 2).toolTip() == "Snabbanteckning"


class TestNoteEditDialog:
    def test_shows_text_and_returns_the_edit_without_outer_blank_space(self) -> None:
        dialog = NoteEditDialog("Titel", "Hej\nDär", heading="Källa")
        assert dialog._edit.toPlainText() == "Hej\nDär"
        dialog._edit.setPlainText("  ny text\nrad två \n\n")
        assert dialog.text == "ny text\nrad två"

    def test_buttons_are_in_swedish(self) -> None:
        from PySide6.QtWidgets import QDialogButtonBox

        dialog = NoteEditDialog("Titel", "")
        box = dialog.findChild(QDialogButtonBox)
        assert box.button(QDialogButtonBox.StandardButton.Save).text() == "Spara"
        assert box.button(QDialogButtonBox.StandardButton.Cancel).text() == "Avbryt"
