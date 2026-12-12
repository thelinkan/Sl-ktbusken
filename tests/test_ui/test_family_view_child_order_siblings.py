"""Layout tests for the sibling row ordering in FamilyView.

The selected person must stay leftmost; siblings follow ordered by birth date,
undated siblings last in stored order.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from slaktbusken.model.event import DateValue, Event, Participant
from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.persistence.settings_io import DiagramSettings
from tests.test_ui.test_family_view import _render


@pytest.fixture(scope="session", autouse=True)
def qapp():
    """Create a QApplication instance for the test session."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _project(selected_year: str | None, sibling_years: list[str | None]) -> ProjectData:
    """Parents p1/p2 with selected person ``sel`` and siblings s0, s1, ... in stored order."""
    persons = [
        Person(id="p1", sex="male", names=[Name(type="birth", given="Far", surname="X")]),
        Person(id="p2", sex="female", names=[Name(type="birth", given="Mor", surname="X")]),
        Person(id="sel", sex="male", names=[Name(type="birth", given="Sel", surname="X")]),
    ]
    sibling_ids = [f"s{i}" for i in range(len(sibling_years))]
    for sid in sibling_ids:
        persons.append(
            Person(id=sid, sex="female", names=[Name(type="birth", given=sid, surname="X")])
        )
    # Stored order: siblings first, selected person last, so storage order cannot
    # accidentally put the selected person leftmost.
    child_ids = [*sibling_ids, "sel"]
    links = [
        ParentChildLink(child_id=c, parent_id=p, parentage_type="biological")
        for c in child_ids
        for p in ("p1", "p2")
    ]
    family = Family(
        id="f1",
        partners=[
            FamilyPartner(person_id="p1", role="father"),
            FamilyPartner(person_id="p2", role="mother"),
        ],
        children=child_ids,
        parent_child_links=links,
    )
    events = []
    for pid, year in [("sel", selected_year), *zip(sibling_ids, sibling_years)]:
        if year is not None:
            events.append(
                Event(
                    id=f"b_{pid}",
                    type="birth",
                    participants=[Participant(person_id=pid, role="subject")],
                    date=DateValue(value=year, precision="year"),
                )
            )
    return ProjectData(
        project=ProjectMetadata(title="T", main_person_id="sel"),
        persons=persons,
        families=[family],
        events=events,
    )


def _sibling_row_ids(data: ProjectData) -> list[str]:
    """Ids of the boxes in the selected person's row, sorted by x."""
    view, _scene = _render(data, "sel", DiagramSettings())
    boxes = view.get_person_boxes()
    selected = next(b for b in boxes if b.person_id == "sel")
    row = [b for b in boxes if abs(b.pos().y() - selected.pos().y()) < 1.0]
    row.sort(key=lambda b: b.pos().x())
    return [b.person_id for b in row]


def test_selected_first_then_siblings_by_birth() -> None:
    """Selected 1912, siblings stored 1914 then 1910: selected, 1910, 1914."""
    data = _project("1912", ["1914", "1910"])
    assert _sibling_row_ids(data) == ["sel", "s1", "s0"]


def test_selected_born_after_all_siblings_still_leftmost() -> None:
    data = _project("1920", ["1914", "1910"])
    assert _sibling_row_ids(data) == ["sel", "s1", "s0"]


def test_undated_siblings_after_dated_in_stored_order() -> None:
    data = _project("1912", [None, "1914", None, "1910"])
    assert _sibling_row_ids(data) == ["sel", "s3", "s1", "s0", "s2"]


# Feature: family-view-child-order, Property 4: The selected person stays first
# **Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5**
@pytest.mark.parametrize(
    "selected_year, sibling_years",
    [
        ("1912", ["1914", "1910"]),
        ("1900", ["1914", "1910"]),
        ("1950", ["1914", "1910", "1930"]),
        (None, ["1914", "1910"]),
        ("1912", [None, None]),
        (None, [None]),
        ("1912", ["1912", "1912"]),
        ("1912", ["1910"]),
    ],
)
def test_property_4_selected_person_stays_first(
    selected_year: str | None, sibling_years: list[str | None]
) -> None:
    ids = _sibling_row_ids(_project(selected_year, sibling_years))
    assert ids[0] == "sel"
    assert sorted(ids) == sorted(["sel", *[f"s{i}" for i in range(len(sibling_years))]])
