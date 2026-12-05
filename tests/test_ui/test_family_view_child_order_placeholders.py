"""Regression tests: placeholders keep their place and rendering leaves data alone.

Covers family-view-child-order task 3.5 (Requirements 2.6, 2.7, 4.1).
"""

from __future__ import annotations

import copy

from slaktbusken.model.event import DateValue, Event, Participant
from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.persistence.settings_io import DiagramSettings
from slaktbusken.ui.widgets.person_box import PersonBoxItem
from slaktbusken.ui.widgets.placeholder_box import PlaceholderBoxItem, PlaceholderRole

from tests.test_ui.test_family_view import _render, qapp  # noqa: F401


def _person(pid: str, sex: str, given: str) -> Person:
    return Person(id=pid, sex=sex, names=[Name(type="birth", given=given, surname="Test")])


def _birth(pid: str, year: int) -> Event:
    return Event(
        id=f"b_{pid}",
        type="birth",
        participants=[Participant(person_id=pid, role="subject")],
        date=DateValue(value=f"{year}-01-01", precision="exact"),
    )


def _family(fid: str, parents: list[tuple[str, str]], children: list[str]) -> Family:
    return Family(
        id=fid,
        partners=[FamilyPartner(person_id=p, role=r) for p, r in parents],
        children=list(children),
        parent_child_links=[
            ParentChildLink(child_id=c, parent_id=p, parentage_type="biological")
            for c in children
            for p, _ in parents
        ],
    )


def _make_project() -> ProjectData:
    """Active person a1 with two partner families and unsorted children.

    Parent family fp has siblings listed out of birth order as well.
    """
    persons = [
        _person("a1", "male", "Aktiv"),
        _person("pa", "female", "PartnerA"),
        _person("pb", "female", "PartnerB"),
        _person("fa", "male", "Far"),
        _person("mo", "female", "Mor"),
        _person("s1", "female", "SyskonSent"),
        _person("s2", "male", "SyskonTidigt"),
        _person("c1", "male", "BarnSent"),
        _person("c2", "female", "BarnTidigt"),
        _person("c3", "male", "BarnB2"),
        _person("c4", "female", "BarnB1"),
    ]
    years = {"s1": 1930, "s2": 1920, "c1": 1960, "c2": 1950, "c3": 1975, "c4": 1970}
    events = [_birth(pid, y) for pid, y in years.items()]
    families = [
        _family("fp", [("fa", "father"), ("mo", "mother")], ["s1", "a1", "s2"]),
        _family("f_a", [("a1", "father"), ("pa", "mother")], ["c1", "c2"]),
        _family("f_b", [("a1", "father"), ("pb", "mother")], ["c3", "c4"]),
    ]
    return ProjectData(
        project=ProjectMetadata(title="Order", main_person_id="a1"),
        persons=persons,
        families=families,
        events=events,
    )


def _render_project(data: ProjectData):
    return _render(data, "a1", DiagramSettings())


def _people_ys(view, ids: set[str]) -> list[float]:
    return [
        b.pos().y()
        for b in view._person_boxes
        if isinstance(b, PersonBoxItem) and b.person_id in ids
    ]


def _placeholders(view, role: PlaceholderRole) -> list[PlaceholderBoxItem]:
    return [p for p in view._placeholder_boxes if p.role == role]


class TestPlaceholderPositions:
    def test_child_placeholder_below_last_child_of_its_block(self) -> None:
        data = _make_project()
        view, _ = _render_project(data)

        blocks = {"f_a": ({"c1", "c2"}, "pa"), "f_b": ({"c3", "c4"}, "pb")}
        child_phs = _placeholders(view, PlaceholderRole.CHILD)
        assert {p.family_id for p in child_phs} == {"f_a", "f_b"}

        for ph in child_phs:
            kids, spouse = blocks[ph.family_id]
            kid_ys = _people_ys(view, kids)
            assert len(kid_ys) == 2
            assert ph.pos().y() > max(kid_ys)
            # Placeholder stays inside its own block: below its spouse box.
            assert ph.pos().y() > _people_ys(view, {spouse})[0]

    def test_child_placeholders_do_not_interleave_blocks(self) -> None:
        data = _make_project()
        view, _ = _render_project(data)
        by_fid = {p.family_id: p for p in _placeholders(view, PlaceholderRole.CHILD)}
        a_ys = _people_ys(view, {"pa", "c1", "c2"})
        b_ys = _people_ys(view, {"pb", "c3", "c4"})
        first, second = (
            (by_fid["f_a"], by_fid["f_b"])
            if min(a_ys) < min(b_ys)
            else (by_fid["f_b"], by_fid["f_a"])
        )
        first_block = a_ys if first.family_id == "f_a" else b_ys
        second_block = b_ys if first.family_id == "f_a" else a_ys
        assert first.pos().y() > max(first_block)
        assert first.pos().y() < min(second_block)
        assert second.pos().y() > max(second_block)

    def test_partner_placeholder_below_last_partner_block(self) -> None:
        data = _make_project()
        view, _ = _render_project(data)

        partner_phs = _placeholders(view, PlaceholderRole.PARTNER)
        assert len(partner_phs) == 1
        partner_y = partner_phs[0].pos().y()

        block_ys = _people_ys(view, {"pa", "pb", "c1", "c2", "c3", "c4"})
        block_ys += [p.pos().y() for p in _placeholders(view, PlaceholderRole.CHILD)]
        assert partner_y > max(block_ys)


class TestFamilyDataNotModified:
    # Feature: family-view-child-order, Property 6: Family data is not modified by rendering
    # **Validates: Requirements 2.6, 2.7, 4.1**
    def test_children_lists_unchanged_after_render(self) -> None:
        data = _make_project()
        before = {f.id: list(f.children) for f in data.families}
        before_full = copy.deepcopy(data.families)

        _render_project(data)

        assert {f.id: list(f.children) for f in data.families} == before
        assert data.families == before_full
        # Sanity: the stored order really is unsorted by birth.
        assert before["f_a"] == ["c1", "c2"]
        assert before["fp"] == ["s1", "a1", "s2"]

    def test_children_lists_unchanged_when_rendering_other_person(self) -> None:
        data = _make_project()
        before = {f.id: list(f.children) for f in data.families}
        _render(data, "fa", DiagramSettings())
        assert {f.id: list(f.children) for f in data.families} == before
