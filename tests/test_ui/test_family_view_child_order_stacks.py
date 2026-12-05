"""Layout tests for the child stacks of the family view, sorted by birth.

Covers Requirements 2.1-2.5 of the family-view-child-order spec.
"""

from __future__ import annotations

from slaktbusken.model.event import DateValue, Event, Participant
from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.persistence.settings_io import DiagramSettings

from tests.test_ui.test_family_view import _render, qapp  # noqa: F401


def _person(pid: str, sex: str, given: str) -> Person:
    return Person(id=pid, sex=sex, names=[Name(type="birth", given=given, surname="Test")])


def _birth(pid: str, value: str) -> Event:
    return Event(
        id=f"b_{pid}",
        type="birth",
        participants=[Participant(person_id=pid, role="subject")],
        date=DateValue(value=value, precision="day"),
    )


def _family(fid: str, father: str, mother: str, children: list[str], parentage: str = "biological") -> Family:
    return Family(
        id=fid,
        partners=[
            FamilyPartner(person_id=father, role="father"),
            FamilyPartner(person_id=mother, role="mother"),
        ],
        children=list(children),
        parent_child_links=[
            ParentChildLink(child_id=c, parent_id=p, parentage_type=parentage)
            for c in children
            for p in (father, mother)
        ],
    )


def _project(persons: list[Person], families: list[Family], births: dict[str, str]) -> ProjectData:
    return ProjectData(
        project=ProjectMetadata(title="Stacks", main_person_id="dad"),
        persons=persons,
        families=families,
        events=[_birth(pid, v) for pid, v in births.items()],
    )


def _y_of(view, person_id: str) -> float:
    boxes = [b for b in view.get_person_boxes() if b.person_id == person_id]
    assert len(boxes) == 1, f"{person_id} drawn {len(boxes)} times"
    return boxes[0].pos().y()


def _ids_top_to_bottom(view, ids: list[str]) -> list[str]:
    return sorted(ids, key=lambda i: _y_of(view, i))


_SETTINGS = DiagramSettings(parentage_show_level="all")


class TestChildStackOrder:
    def test_one_partner_children_sorted_by_birth(self) -> None:
        """Rut (1955) stored before Karl Arne (1954): Karl Arne is drawn above."""
        data = _project(
            [_person("dad", "male", "Far"), _person("mom", "female", "Mor"),
             _person("rut", "female", "Rut"), _person("karl", "male", "Karl Arne")],
            [_family("f1", "dad", "mom", ["rut", "karl"])],
            {"rut": "1955-05-04", "karl": "1954-01-15"},
        )
        view, _ = _render(data, "dad", _SETTINGS)
        assert _y_of(view, "karl") < _y_of(view, "rut")

    def test_two_partners_each_stack_sorted_separately(self) -> None:
        data = _project(
            [_person("dad", "male", "Far"),
             _person("m1", "female", "Mor1"), _person("m2", "female", "Mor2"),
             _person("a1", "male", "A1"), _person("a2", "male", "A2"),
             _person("b1", "male", "B1"), _person("b2", "male", "B2")],
            [_family("f1", "dad", "m1", ["a2", "a1"]),
             _family("f2", "dad", "m2", ["b2", "b1"])],
            {"a1": "1950-01-01", "a2": "1952-01-01", "b1": "1960-01-01", "b2": "1962-01-01"},
        )
        view, _ = _render(data, "dad", _SETTINGS)
        assert _y_of(view, "a1") < _y_of(view, "a2")
        assert _y_of(view, "b1") < _y_of(view, "b2")
        # Partner order is unchanged (stored order m1, m2), and stacks stay in
        # their own partner's block.
        assert _y_of(view, "m1") < _y_of(view, "m2")
        assert max(_y_of(view, "a1"), _y_of(view, "a2")) < min(
            _y_of(view, "b1"), _y_of(view, "b2")
        )

    def test_biological_and_foster_family_form_one_sorted_stack(self) -> None:
        """Same partner, biological + foster family: one stack ordered by birth."""
        persons = [_person("dad", "male", "Far"), _person("mom", "female", "Mor"),
                   _person("bio_late", "male", "BioLate"),
                   _person("foster_early", "female", "FosterEarly"),
                   _person("bio_mid", "female", "BioMid")]
        bio = _family("fbio", "dad", "mom", ["bio_late", "bio_mid"])
        foster = Family(
            id="ffos",
            partners=[FamilyPartner(person_id="dad", role="partner"),
                      FamilyPartner(person_id="mom", role="partner")],
            children=["foster_early"],
            parent_child_links=[
                ParentChildLink(child_id="foster_early", parent_id=p, parentage_type="foster")
                for p in ("dad", "mom")
            ],
            event_ids=["evx"],
        )
        data = _project(persons, [bio, foster],
                        {"bio_late": "1960-01-01", "bio_mid": "1957-01-01",
                         "foster_early": "1955-01-01"})
        view, _ = _render(data, "dad", _SETTINGS)
        assert len([b for b in view.get_person_boxes() if b.person_id == "mom"]) == 1
        assert _ids_top_to_bottom(view, ["bio_late", "bio_mid", "foster_early"]) == [
            "foster_early", "bio_mid", "bio_late",
        ]

    def test_undated_children_below_dated_in_stored_order(self) -> None:
        data = _project(
            [_person("dad", "male", "Far"), _person("mom", "female", "Mor"),
             _person("u1", "male", "U1"), _person("late", "female", "Late"),
             _person("u2", "male", "U2"), _person("early", "female", "Early")],
            [_family("f1", "dad", "mom", ["u1", "late", "u2", "early"])],
            {"late": "1970-01-01", "early": "1965-01-01"},
        )
        view, _ = _render(data, "dad", _SETTINGS)
        assert _ids_top_to_bottom(view, ["u1", "late", "u2", "early"]) == [
            "early", "late", "u1", "u2",
        ]
