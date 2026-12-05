"""Zoomed far out: text bars instead of text, and a magnifier that follows the mouse.

Below person_box.SIMPLIFIED_LOD a person box is painted as its outline with one
thin grey bar per text line. The diagram view then draws a circular lens under
the mouse in which every box shows only its name and years, at one slim height.
A click in the lens zooms in on that spot; a click on an add-parent placeholder
adds the parent instead and moves the cursor and lens to the new box.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsScene, QStyleOptionGraphicsItem

import slaktbusken.ui.diagram_panel as diagram_panel
import slaktbusken.ui.widgets.person_box as pb
from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.persistence.settings_io import DiagramSettings, PersonBoxConfig
from slaktbusken.ui.diagram_panel import DiagramPanel, ZoomableGraphicsView
from slaktbusken.ui.widgets.person_box import (
    SIMPLIFIED_LOD,
    PersonBoxItem,
    lens_detail,
    lifespan_text,
)
from slaktbusken.ui.widgets.placeholder_box import PlaceholderBoxItem

ZOOMED_OUT = SIMPLIFIED_LOD / 2


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class _RecordingPainter(QPainter):
    """A real painter that also records texts, bars and box outlines."""

    def __init__(self, device) -> None:
        super().__init__(device)
        self.texts: list[str] = []
        self.bars: list[QRectF] = []
        self.outlines: list[tuple[QRectF, str]] = []

    def drawText(self, *args):  # noqa: N802 - Qt name
        self.texts.append(str(args[-1]))
        return super().drawText(*args)

    def drawRect(self, rect):  # noqa: N802 - Qt name
        self.bars.append(QRectF(rect))
        return super().drawRect(rect)

    def drawRoundedRect(self, rect, *args):  # noqa: N802 - Qt name
        self.outlines.append((QRectF(rect), self.pen().color().name()))
        return super().drawRoundedRect(rect, *args)


def _box(**data: str) -> PersonBoxItem:
    display = {
        "name": "Anna Andersson",
        "sex": "F",
        "birth_date": "1900-01-01",
        "death_date": "1975-03-02",
        "birth_place": "Borgunda",
        "occupation": "Lärare",
    }
    display.update(data)
    config = PersonBoxConfig(
        name=True, birth_date=True, death_date=True, birth_place=True, occupation=True
    )
    return PersonBoxItem("p1", display, config)


def _paint(box: PersonBoxItem, scale: float) -> _RecordingPainter:
    image = QImage(400, 300, QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    painter = _RecordingPainter(image)
    painter.scale(scale, scale)
    box.paint(painter, QStyleOptionGraphicsItem(), None)
    painter.end()
    return painter


# ---------------------------------------------------------------------------
# Zoomed out: outline plus thin bars
# ---------------------------------------------------------------------------


def test_zoomed_out_box_draws_thin_bars_instead_of_text() -> None:
    box = _box()
    painter = _paint(box, ZOOMED_OUT)
    assert painter.texts == []
    lines = [line for line in box._lines if line.strip()]
    assert len(painter.bars) == len(lines) >= 3
    assert all(bar.height() == pytest.approx(pb._LINE_HEIGHT * 0.2) for bar in painter.bars)
    # Bars follow the text length and stay inside the box.
    assert len({round(bar.width()) for bar in painter.bars}) > 1
    assert all(bar.right() <= pb._BOX_WIDTH - pb._PADDING for bar in painter.bars)


def test_box_shows_text_at_normal_zoom() -> None:
    painter = _paint(_box(), 1.0)
    assert "Lärare" in " ".join(painter.texts)
    assert painter.bars == []


@pytest.mark.parametrize("flag", ["is_ancestor", "is_descendant"])
def test_zoomed_out_ancestor_and_descendant_outlines_are_not_red(flag: str) -> None:
    painter = _paint(_box(**{flag: "1"}), ZOOMED_OUT)
    assert [colour for _rect, colour in painter.outlines] == [pb._BORDER_COLOR.name()]


def test_zoomed_out_selection_and_main_person_keep_their_colour() -> None:
    selected = _box()
    selected.set_selected(True)
    assert _paint(selected, ZOOMED_OUT).outlines[0][1] == pb._SELECTED_BORDER_COLOR.name()
    main = _box(is_main_person="1")
    assert _paint(main, ZOOMED_OUT).outlines[0][1] == pb._MAIN_PERSON_BORDER_COLOR.name()


def test_full_detail_keeps_text_at_small_scale_for_printing() -> None:
    with pb.full_detail():
        painter = _paint(_box(), ZOOMED_OUT)
    assert painter.texts and painter.bars == []


# ---------------------------------------------------------------------------
# Inside the magnifier: name and years at one slim height
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("birth", "death", "expected"),
    [
        ("1900-01-01", "1975-03-02", "1900–1975"),
        ("omkring 1850", None, "1850–"),
        ("1900", "Datum okänt", "1900–?"),
        (None, "1975", "–1975"),
        ("före 1700", "efter 1760", "1700–1760"),
        (None, None, ""),
    ],
)
def test_lifespan_text(birth, death, expected) -> None:
    assert lifespan_text(birth, death) == expected


def test_lens_box_shows_only_name_and_years_at_slim_height() -> None:
    box = _box(name="Anna Ek")  # short: never elided, whatever the font metrics
    assert box.box_height > pb._BOX_HEIGHT_MIN  # a tall box normally
    with lens_detail():
        painter = _paint(box, 0.6)
    assert painter.texts == ["Anna Ek", "1900–1975"]
    outline, _colour = painter.outlines[0]
    assert outline.height() == pytest.approx(pb._BOX_HEIGHT_MIN)
    # Centred on the real box so mid-height connection lines still meet it.
    assert outline.center().y() == pytest.approx(box.box_height / 2)


# ---------------------------------------------------------------------------
# The magnifier in the view
# ---------------------------------------------------------------------------


def test_magnifier_renders_the_area_under_the_mouse() -> None:
    scene = QGraphicsScene()
    scene.setBackgroundBrush(QColor("#f0f0f0"))
    box = _box()
    scene.addItem(box)
    view = ZoomableGraphicsView(scene)
    view.resize(600, 400)
    view.show()
    QApplication.processEvents()
    try:
        view.set_zoom(ZOOMED_OUT)
        spot = box.sceneBoundingRect().center()
        view.centerOn(spot)
        QApplication.processEvents()
        cursor = view.mapFromScene(spot)

        view.set_lens_position(None)
        assert not view.lens_visible()
        without = view.viewport().grab().toImage()

        view.set_lens_position(cursor)
        assert view.lens_visible()
        assert view.viewport().grab().toImage() != without

        view.set_zoom(1.0)  # no magnifier at normal zoom
        assert not view.lens_visible()
    finally:
        view.close()


def test_lens_hides_when_mouse_leaves() -> None:
    view = ZoomableGraphicsView(QGraphicsScene())
    view.set_zoom(ZOOMED_OUT)
    view.set_lens_position(QPoint(50, 50))
    assert view.lens_visible()
    view.viewportEvent(QEvent(QEvent.Type.Leave))
    assert not view.lens_visible()


# ---------------------------------------------------------------------------
# Clicking in the magnifier (through the real diagram panel)
# ---------------------------------------------------------------------------


@pytest.fixture
def panel():
    project = ProjectData(
        project=ProjectMetadata(title="t", main_person_id="p0"),
        persons=[Person(id="p0", sex="M", names=[Name(type="birth", given="A", surname="B")])],
    )
    from slaktbusken.ui.main_window import ViewType

    widget = DiagramPanel()
    widget.resize(800, 600)
    widget.show()
    widget._project_data = project
    widget._person_box_config = PersonBoxConfig(name=True)
    widget.set_diagram_settings(DiagramSettings())
    widget._active_person_id = "p0"
    widget.switch_view(ViewType.ANCESTRY)
    QApplication.processEvents()
    yield widget
    widget.close()


def _aim_lens_at(panel: DiagramPanel, item) -> QPoint:
    view = panel.view
    view.set_zoom(ZOOMED_OUT)
    view.centerOn(item.sceneBoundingRect().center())
    QApplication.processEvents()
    pos = view.mapFromScene(item.sceneBoundingRect().center())
    view.set_lens_position(pos)
    assert view.lens_visible()
    return pos


def _items(panel: DiagramPanel, cls) -> list:
    return [item for item in panel._scene.items() if isinstance(item, cls)]


def test_click_on_a_box_in_the_magnifier_zooms_in_there(panel) -> None:
    box = _items(panel, PersonBoxItem)[0]
    # Room to scroll, as in a real tree (a tiny scene is centred, not scrolled).
    panel._scene.setSceneRect(-5000, -5000, 10000, 10000)
    pos = _aim_lens_at(panel, box)
    spot = panel.view.mapToScene(pos)
    QTest.mouseClick(panel.view.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    QApplication.processEvents()
    assert panel.view.zoom_factor == pytest.approx(1.0)
    assert not panel.view.lens_visible()
    # The clicked spot stays under the cursor.
    assert (panel.view.mapFromScene(spot) - pos).manhattanLength() <= 2


def test_drag_in_the_magnifier_pans_without_zooming(panel) -> None:
    pos = _aim_lens_at(panel, _items(panel, PersonBoxItem)[0])
    viewport = panel.view.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=pos)
    QTest.mouseMove(viewport, pos + QPoint(60, 0))
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=pos + QPoint(60, 0))
    QApplication.processEvents()
    assert panel.view.zoom_factor == pytest.approx(ZOOMED_OUT)


def test_adding_a_parent_in_the_magnifier_follows_the_new_box(panel, monkeypatch) -> None:
    moved: list[QPoint] = []
    monkeypatch.setattr(diagram_panel.QCursor, "setPos", staticmethod(moved.append))
    project = panel._project_data

    def add_father(role: str, family_id: str) -> None:
        project.persons.append(
            Person(id="far", sex="M", names=[Name(type="birth", given="Far", surname="B")])
        )
        project.families.append(
            Family(
                id="f1",
                partners=[FamilyPartner(person_id="far", role="father")],
                children=["p0"],
                parent_child_links=[
                    ParentChildLink(child_id="p0", parent_id="far", parentage_type="biological")
                ],
            )
        )
        panel.set_project_data(project)

    roles: list[str] = []
    panel.placeholder_clicked.connect(lambda role, _family: roles.append(role))
    panel.placeholder_clicked.connect(add_father)

    father_slot = next(
        item for item in _items(panel, PlaceholderBoxItem) if item.role.name.lower() == "father"
    )
    pos = _aim_lens_at(panel, father_slot)
    QTest.mouseClick(panel.view.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    QApplication.processEvents()

    assert roles == ["father"]
    assert panel.view.zoom_factor == pytest.approx(ZOOMED_OUT)  # no zoom-in
    father = next(item for item in _items(panel, PersonBoxItem) if item.person_id == "far")
    expected = panel.view.mapFromScene(father.sceneBoundingRect().center())
    assert panel.view._lens_pos == expected
    assert moved == [panel.view.viewport().mapToGlobal(expected)]
