"""Spara and Avbryt sit under the scroll area of the event editor, always in view."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.ui.editors.event_editor import EventEditor


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def editor() -> EventEditor:
    data = ProjectData(
        project=ProjectMetadata(title="T"),
        persons=[Person(id="p1", sex="M", names=[Name(type="birth", given="A", surname="B")])],
    )
    editor = EventEditor(data, subject_person_id="p1")
    editor.resize(800, 500)
    editor.show()
    QApplication.processEvents()
    return editor


def test_buttons_and_status_are_outside_the_scrolling_content(editor: EventEditor) -> None:
    content = editor._scroll_area.widget()
    for widget in (editor._ui.save_button, editor._ui.cancel_button, editor._ui.status_label):
        assert not content.isAncestorOf(widget)
        assert editor.isAncestorOf(widget)


def test_buttons_are_below_the_scroll_area_and_inside_the_window(editor: EventEditor) -> None:
    scroll_bottom = editor._scroll_area.geometry().bottom()
    for button in (editor._ui.save_button, editor._ui.cancel_button):
        top = button.mapTo(editor, button.rect().topLeft()).y()
        bottom = button.mapTo(editor, button.rect().bottomLeft()).y()
        assert top > scroll_bottom
        assert bottom <= editor.height()


def test_status_message_is_shown_above_the_buttons(editor: EventEditor) -> None:
    status_top = editor._ui.status_label.mapTo(editor, editor._ui.status_label.rect().topLeft()).y()
    button_top = editor._ui.save_button.mapTo(editor, editor._ui.save_button.rect().topLeft()).y()
    assert editor._ui.status_label.parent() is not editor._scroll_area.widget()
    assert status_top < button_top


def test_buttons_stay_put_when_the_form_is_scrolled(editor: EventEditor) -> None:
    button = editor._ui.save_button
    before = button.mapTo(editor, button.rect().topLeft())
    bar = editor._scroll_area.verticalScrollBar()
    bar.setValue(bar.maximum())
    QApplication.processEvents()
    assert button.mapTo(editor, button.rect().topLeft()) == before


def test_button_order_and_labels_are_unchanged(editor: EventEditor) -> None:
    layout = editor._ui.buttons_layout
    texts = [
        layout.itemAt(i).widget().text()
        for i in range(layout.count())
        if isinstance(layout.itemAt(i).widget(), QPushButton)
    ]
    assert texts == ["Spara", "Avbryt"]


def test_cancel_emits_cancel_requested(editor: EventEditor) -> None:
    seen: list[bool] = []
    editor.cancel_requested.connect(lambda: seen.append(True))
    editor._ui.cancel_button.click()
    assert seen == [True]


def test_validation_message_is_visible_outside_the_scroll_area(editor: EventEditor) -> None:
    editor._update_status("Något saknas.")
    assert editor._ui.status_label.text() == "Något saknas."
    assert editor._ui.status_label.isVisible()
    assert not editor._scroll_area.widget().isAncestorOf(editor._ui.status_label)


def test_sections_added_in_setup_are_still_inside_the_scrolling_content(editor: EventEditor) -> None:
    content = editor._scroll_area.widget()
    assert content.isAncestorOf(editor._research_section)
    assert content.isAncestorOf(editor._photo_group)
    assert content.isAncestorOf(editor._event_media_group)
