"""Tests for the profile photo reaching the card's top and left border."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QStyleOptionGraphicsItem

from slaktbusken.persistence.settings_io import PersonBoxConfig
from slaktbusken.ui.widgets.person_box import PersonBoxItem

_RED = QColor(255, 0, 0)
_ORANGE = QColor(0xF3, 0x9C, 0x12)
_BACKGROUND = QColor("#808080")


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _photo(width: int = 100, height: int = 60) -> QPixmap:
    pixmap = QPixmap(width, height)
    pixmap.fill(_RED)
    return pixmap


def _card(photo: QPixmap | None, **extra) -> PersonBoxItem:
    data = {"name": "Test Person", "sex": None, "profile_photo": photo}
    data.update(extra)
    return PersonBoxItem("p", data, PersonBoxConfig(photo=True))


def _render(card: PersonBoxItem) -> QImage:
    image = QImage(260, int(card.box_height) + 20, QImage.Format.Format_RGB32)
    image.fill(_BACKGROUND)
    painter = QPainter(image)
    painter.translate(10, 10)
    card.paint(painter, QStyleOptionGraphicsItem())
    painter.end()
    return image


def _px(image: QImage, x: int, y: int) -> QColor:
    return image.pixelColor(x + 10, y + 10)


def test_text_keeps_its_position() -> None:
    # Text starts at padding (8) + 48, as before.
    assert _card(_photo())._get_photo_text_offset() == 48.0


def test_photo_reaches_the_top_left_border_and_fills_the_square() -> None:
    image = _render(_card(_photo()))
    # Close to the corner, along the top and left edges, and at the far
    # end of the square: all photo (the image is cropped to fill the square).
    for x, y in [(3, 3), (3, 24), (24, 3), (46, 46), (46, 3), (3, 46)]:
        assert _px(image, x, y) == _RED, (x, y)


def test_photo_ends_after_48_pixels() -> None:
    image = _render(_card(_photo()))
    assert _px(image, 49, 24) != _RED


def test_minimum_height_card_photo_reaches_the_bottom_with_a_rounded_corner() -> None:
    card = _card(_photo())
    assert card.box_height == 50.0
    image = _render(card)
    assert _px(image, 24, 48) == _RED
    assert _px(image, 3, 46) == _RED
    assert _px(image, 0, 49) != _RED


def test_tall_card_photo_stays_a_square() -> None:
    card = _card(
        _photo(),
        birth_date="1900-01-01", birth_place="Falun", death_date="1980-02-02",
        death_place="Borlänge", occupation="Smed",
    )
    card._lines = card._lines + ["x"] * 4  # make the card clearly taller
    assert card.box_height > 60
    image = _render(card)
    assert _px(image, 24, 46) == _RED
    assert _px(image, 24, 52) != _RED


def test_top_left_corner_is_rounded_and_does_not_stick_out() -> None:
    image = _render(_card(_photo()))
    # The corner pixel is outside the rounded card: it must not show the photo
    # and must not be the photo's red either on the outside of the border.
    assert _px(image, 0, 0) != _RED
    assert _px(image, -1, -1) == _BACKGROUND


def test_border_is_drawn_on_top_of_the_photo() -> None:
    image = _render(_card(_photo(), is_main_person=True))
    # The orange 2.5 px main person border covers the photo's edge.
    assert _px(image, 24, 0) == _ORANGE
    assert _px(image, 0, 24) == _ORANGE
    assert _px(image, 24, 4) == _RED


def test_card_without_photo_is_unchanged() -> None:
    image = _render(_card(None))
    assert _px(image, 3, 3) == QColor(255, 255, 255)


def test_photo_does_not_cover_the_rest_of_the_card() -> None:
    card = _card(_photo(), is_main_person=True)
    image = _render(card)
    # The right border and the area below the photo keep the card look.
    assert _px(image, 239, int(card.box_height / 2)) == _ORANGE
    assert _px(image, 100, int(card.box_height) - 1) in (_ORANGE, QColor(255, 255, 255))


@pytest.mark.parametrize("size", [(48, 48), (20, 200), (300, 40), (1, 1)])
def test_any_image_shape_fills_the_square(size: tuple[int, int]) -> None:
    image = _render(_card(_photo(*size)))
    assert _px(image, 24, 24) == _RED
    assert _px(image, 46, 46) == _RED


# ---------------------------------------------------------------------------
# Sharpness: the photo is made for the zoom it is shown at
# ---------------------------------------------------------------------------


def _render_scaled(card: PersonBoxItem, scale: float) -> QImage:
    image = QImage(int(260 * scale), int((card.box_height + 20) * scale), QImage.Format.Format_RGB32)
    image.fill(_BACKGROUND)
    painter = QPainter(image)
    painter.scale(scale, scale)
    painter.translate(10, 10)
    card.paint(painter, QStyleOptionGraphicsItem())
    painter.end()
    return image


@pytest.mark.parametrize(
    "scale, expected_side",
    [(1.0, 48), (1.5, 72), (2.0, 96), (2.5, 144), (3.0, 144), (4.0, 192)],
)
def test_tile_has_as_many_pixels_as_the_screen_shows(scale: float, expected_side: int) -> None:
    card = _card(_photo(400, 400))
    _render_scaled(card, scale)
    assert card._photo_tile.width() == expected_side


def test_tile_never_has_more_detail_than_the_source() -> None:
    card = _card(_photo(30, 30))
    _render_scaled(card, 4.0)
    # A 30 px source gives no more than the 48 px card size.
    assert card._photo_tile.width() == 48


def test_tile_is_remade_only_when_the_zoom_step_changes() -> None:
    card = _card(_photo(400, 400))
    _render_scaled(card, 2.0)
    tile = card._photo_tile
    _render_scaled(card, 1.9)  # same step (2.0)
    assert card._photo_tile is tile
    _render_scaled(card, 3.0)
    assert card._photo_tile is not tile


def test_zoomed_photo_edges_stay_sharp() -> None:
    # Left half black, right half white, 480 px wide: at 3x the transition in
    # the card must be at most a couple of pixels, not a 3x stretched blur.
    pixmap = QPixmap(480, 480)
    pixmap.fill(QColor(255, 255, 255))
    painter = QPainter(pixmap)
    painter.fillRect(0, 0, 240, 480, QColor(0, 0, 0))
    painter.end()
    image = _render_scaled(_card(pixmap), 3.0)
    row = [image.pixelColor(x, 3 * 10 + 60).red() for x in range(30, 30 + 144)]
    in_between = [v for v in row if 20 < v < 235]
    assert len(in_between) <= 2, in_between
    assert row[10] < 20 and row[-10] > 235
