"""Tests for the lineage-colored person-box borders (paint and wiring)."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QGraphicsScene, QStyleOptionGraphicsItem

from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.persistence.settings_io import DiagramSettings, PersonBoxConfig
from slaktbusken.ui.diagram_panel import DiagramPanel
from slaktbusken.ui.main_window import ViewType
from slaktbusken.ui.widgets.person_box import PersonBoxItem

_LEFT = "#2255cc"
_RIGHT = "#cc5522"


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


# ---------------------------------------------------------------------------
# Painting
# ---------------------------------------------------------------------------


def _display(**extra) -> dict:
    data = {
        "name": "Test Person",
        "sex": None,
        "is_ancestor": False,
        "is_descendant": False,
        "is_main_person": False,
    }
    data.update(extra)
    return data


def _render(box: PersonBoxItem) -> QImage:
    """Paint *box* to an image with a 10 px margin and no anti-aliasing."""
    height = int(box.box_height) + 20
    image = QImage(260, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#808080"))
    painter = QPainter(image)
    painter.translate(10, 10)
    box.paint(painter, QStyleOptionGraphicsItem())
    painter.end()
    return image


def _pixel(image: QImage, x: float, y: float) -> str:
    return image.pixelColor(int(x) + 10, int(y) + 10).name()


class TestPaint:
    def test_solid_border_uses_the_lineage_color(self) -> None:
        box = PersonBoxItem("p", _display(lineage_colors=(_LEFT,)), PersonBoxConfig())
        image = _render(box)
        assert _pixel(image, 120, 0) == _LEFT
        assert _pixel(image, 0, box.box_height / 2) == _LEFT
        assert _pixel(image, 239, box.box_height / 2) == _LEFT

    def test_split_border_left_half_and_right_half(self) -> None:
        box = PersonBoxItem(
            "p", _display(lineage_colors=(_LEFT, _RIGHT)), PersonBoxConfig()
        )
        image = _render(box)
        height = box.box_height
        # Top and bottom edges.
        assert _pixel(image, 60, 0) == _LEFT
        assert _pixel(image, 180, 0) == _RIGHT
        assert _pixel(image, 60, height - 1) == _LEFT
        assert _pixel(image, 180, height - 1) == _RIGHT
        # Side edges.
        assert _pixel(image, 0, height / 2) == _LEFT
        assert _pixel(image, 239, height / 2) == _RIGHT

    def test_equal_colors_give_a_solid_border(self) -> None:
        box = PersonBoxItem(
            "p", _display(lineage_colors=(_LEFT, _LEFT)), PersonBoxConfig()
        )
        assert len(box.lineage_colors) == 1
        assert _pixel(_render(box), 180, 0) == _LEFT

    def test_main_person_keeps_its_highlight(self) -> None:
        box = PersonBoxItem(
            "p",
            _display(lineage_colors=(_LEFT,), is_main_person=True),
            PersonBoxConfig(),
        )
        assert _pixel(_render(box), 120, 0) == QColor(0xF3, 0x9C, 0x12).name()

    def test_selection_keeps_its_highlight(self) -> None:
        box = PersonBoxItem("p", _display(lineage_colors=(_LEFT,)), PersonBoxConfig())
        box.set_selected(True)
        assert _pixel(_render(box), 120, 0) == QColor(0, 120, 215).name()

    def test_without_lineage_data_the_old_borders_are_used(self) -> None:
        ancestor = PersonBoxItem("p", _display(is_ancestor=True), PersonBoxConfig())
        assert ancestor.lineage_colors == ()
        assert _pixel(_render(ancestor), 120, 0) == QColor(0xC0, 0x39, 0x2B).name()
        plain = PersonBoxItem("p", _display(), PersonBoxConfig())
        assert _pixel(_render(plain), 120, 0) == QColor(80, 80, 80).name()

    def test_lineage_replaces_ancestor_border(self) -> None:
        box = PersonBoxItem(
            "p", _display(is_ancestor=True, lineage_colors=(_LEFT,)), PersonBoxConfig()
        )
        assert _pixel(_render(box), 120, 0) == _LEFT


# ---------------------------------------------------------------------------
# Wiring through the panel and views
# ---------------------------------------------------------------------------


def _person(pid: str, sex: str) -> Person:
    return Person(id=pid, sex=sex, names=[Name(type="birth", given=pid, surname="X")])


def _family(fid: str, father: str, mother: str, children: list[str]) -> Family:
    parents = [father, mother]
    return Family(
        id=fid,
        partners=[
            FamilyPartner(person_id=father, role="father"),
            FamilyPartner(person_id=mother, role="mother"),
        ],
        children=children,
        parent_child_links=[
            ParentChildLink(child_id=c, parent_id=p, parentage_type="biological")
            for c in children
            for p in parents
        ],
    )


def _project() -> ProjectData:
    """me <- (dad, mom); dad <- (gf, gm); sister is a sibling of me."""
    persons = [
        _person("me", "M"),
        _person("sister", "F"),
        _person("dad", "M"),
        _person("mom", "F"),
        _person("gf", "M"),
        _person("gm", "F"),
        _person("kid", "M"),
        _person("wife", "F"),
    ]
    return ProjectData(
        project=ProjectMetadata(title="Test", main_person_id="me"),
        persons=persons,
        families=[
            _family("f1", "dad", "mom", ["me", "sister"]),
            _family("f2", "gf", "gm", ["dad"]),
            _family("f3", "me", "wife", ["kid"]),
        ],
    )


def _panel(view: ViewType, lineage: bool) -> DiagramPanel:
    panel = DiagramPanel()
    panel._project_data = _project()
    panel._person_box_config = PersonBoxConfig()
    panel._diagram_settings = DiagramSettings(lineage_colors=lineage)
    panel._active_person_id = "me"
    panel._current_view = view
    panel._refresh_diagram()
    return panel


def _boxes(panel: DiagramPanel) -> dict[str, PersonBoxItem]:
    views = {
        ViewType.FAMILY: panel._family_view,
        ViewType.ANCESTRY: panel._ancestry_view,
        ViewType.DESCENDANTS: panel._descendants_view,
    }
    return {b.person_id: b for b in views[panel._current_view].get_person_boxes()}


class TestWiring:
    def test_setting_off_gives_no_lineage_data(self) -> None:
        panel = _panel(ViewType.FAMILY, lineage=False)
        assert panel._compute_lineage_colors() is None
        assert all(b.lineage_colors == () for b in _boxes(panel).values())

    def test_no_main_person_gives_no_lineage_data(self) -> None:
        panel = _panel(ViewType.FAMILY, lineage=True)
        panel._project_data.project.main_person_id = None
        assert panel._compute_lineage_colors() is None

    def test_family_view_gets_lineage_colors(self) -> None:
        boxes = _boxes(_panel(ViewType.FAMILY, lineage=True))
        assert len(boxes["dad"].lineage_colors) == 1
        assert len(boxes["mom"].lineage_colors) == 1
        assert boxes["dad"].lineage_colors != boxes["mom"].lineage_colors
        # The sister has both parents' colors (father first).
        assert boxes["sister"].lineage_colors == (
            boxes["dad"].lineage_colors[0],
            boxes["mom"].lineage_colors[0],
        )
        # The main person and in-laws have no lineage color.
        assert boxes["me"].lineage_colors == ()

    def test_ancestry_view_gets_lineage_colors(self) -> None:
        boxes = _boxes(_panel(ViewType.ANCESTRY, lineage=True))
        assert len(boxes["dad"].lineage_colors) == 1
        assert len(boxes["gf"].lineage_colors) == 1
        assert boxes["me"].lineage_colors == ()

    def test_descendants_view_gets_lineage_colors_only_for_blood_lines(self) -> None:
        panel = _panel(ViewType.DESCENDANTS, lineage=True)
        panel._active_person_id = "dad"
        panel._refresh_diagram()
        boxes = _boxes(panel)
        # The sister is a blood relative through both parents.
        assert len(boxes["sister"].lineage_colors) == 2
        assert len(boxes["dad"].lineage_colors) == 1
        # The main person and the main person's own child have no lineage color.
        assert boxes["me"].lineage_colors == ()
        assert boxes["kid"].lineage_colors == ()

    def test_dark_background_gives_lighter_colors(self) -> None:
        light = _panel(ViewType.FAMILY, lineage=True)
        light_colors = light._compute_lineage_colors()
        dark = _panel(ViewType.FAMILY, lineage=True)
        dark._diagram_settings.background_color = "#202020"
        dark_colors = dark._compute_lineage_colors()
        assert light_colors["dad"] != dark_colors["dad"]
        assert QColor(dark_colors["dad"][0]).lightnessF() > QColor(
            light_colors["dad"][0]
        ).lightnessF()


class TestPerformance:
    def test_large_tree_is_computed_quickly(self) -> None:
        """A 12-generation binary ancestor tree (8000+ people) stays fast."""
        persons: list[Person] = [_person("me", "M")]
        families: list[Family] = []
        frontier = ["me"]
        counter = 0
        for _ in range(12):
            next_frontier: list[str] = []
            for child in frontier:
                counter += 1
                dad, mom = f"d{counter}", f"m{counter}"
                persons.extend([_person(dad, "M"), _person(mom, "F")])
                families.append(_family(f"fam{counter}", dad, mom, [child]))
                next_frontier.extend([dad, mom])
            frontier = next_frontier
        data = ProjectData(
            project=ProjectMetadata(title="Big", main_person_id="me"),
            persons=persons,
            families=families,
        )

        from slaktbusken.services.lineage_color_service import LineageColorService
        from slaktbusken.ui.lineage_palette import resolve_colors

        start = time.perf_counter()
        result = resolve_colors(LineageColorService(data).compute("me"))
        elapsed = time.perf_counter() - start

        assert len(result) == len(persons) - 1
        assert elapsed < 2.0
