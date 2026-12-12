"""Event type combo order in the event editor (extend-filter 19.2).

Covers Requirements 10.16, 10.17.
"""

from __future__ import annotations

import pytest
from hypothesis import given, strategies as st
from PySide6.QtWidgets import QApplication, QDialog

from slaktbusken.model.event import Event, Participant
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData
from slaktbusken.ui import swedish_locale as sv
from slaktbusken.ui.editors.event_editor import ALL_EVENT_TYPES, EventEditor
from slaktbusken.ui.editors.person_editor import PersonEditor

EXPECTED_LABELS = [
    "Födelse", "Dop", "Förlovning", "Vigsel", "Död", "Begravning", "Flytt",
    "Emigration", "Immigration", "Adoption", "Adoption upphörde", "Fosterhem",
    "Fosterhem upphörde", "Konfirmation", "Välsignelse", "Kremering", "Examen",
    "Folkräkning", "Namnbyte", "Pension", "Testamente", "Skilsmässa",
    "Skilsmässoansökan", "Första nattvarden", "Anpassad individuell händelse",
    "Anpassad familjehändelse",
]


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture()
def project() -> ProjectData:
    pd = ProjectData()
    pd.persons.append(
        Person(id="p1", sex="male", names=[Name(type="birth", given="Erik", surname="S")])
    )
    return pd


def _items(editor: EventEditor) -> list[tuple[str, str]]:
    combo = editor._ui.type_combo
    return [(combo.itemData(i), combo.itemText(i)) for i in range(combo.count())]


def _assert_order(items: list[tuple[str, str]]) -> None:
    keys = [k for k, _ in items]
    n = len(EXPECTED_LABELS)
    assert [t for _, t in items[:n]] == EXPECTED_LABELS
    listed = set(sv.EVENT_TYPE_DISPLAY_ORDER)
    assert keys[n:] == [k for k in ALL_EVENT_TYPES if k not in listed]
    assert len(set(keys)) == len(keys)
    assert sorted(keys) == sorted(ALL_EVENT_TYPES)


def test_new_event_combo_order(project):
    editor = EventEditor(project, subject_person_id="p1")
    _assert_order(_items(editor))
    assert "gender_correction" in [k for k, _ in _items(editor)][len(EXPECTED_LABELS):]


def test_editing_event_preselects_its_type(project):
    event = Event(
        id="e1", type="burial",
        participants=[Participant(person_id="p1", role="begravd")],
    )
    editor = EventEditor(project, event=event)
    _assert_order(_items(editor))
    assert editor._ui.type_combo.currentData() == "burial"


def test_add_event_dialog_from_person_editor_uses_order(project, monkeypatch):
    seen: list[list[tuple[str, str]]] = []

    def _fake_exec(dialog):
        inner = dialog.findChild(EventEditor)
        seen.append(_items(inner))
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", _fake_exec)
    editor = PersonEditor(project, person=project.persons[0])
    editor._on_add_event()
    assert len(seen) == 1
    _assert_order(seen[0])


def test_order_event_types_examples():
    assert sv.order_event_types(["death", "zzz", "birth", "aaa", "death"]) == [
        "birth", "death", "zzz", "aaa",
    ]
    assert sv.order_event_types([]) == []


@given(st.lists(st.sampled_from(sorted(sv.EVENT_TYPE_LABELS) + ["x1", "x2", "x3"])))
def test_order_event_types_properties(keys):
    out = sv.order_event_types(keys)
    assert sorted(out) == sorted(set(keys))
    order = list(sv.EVENT_TYPE_DISPLAY_ORDER)
    listed = [k for k in out if k in order]
    assert out[: len(listed)] == listed
    assert listed == sorted(listed, key=order.index)
    unlisted_in = [k for k in dict.fromkeys(keys) if k not in order]
    assert out[len(listed):] == unlisted_in
