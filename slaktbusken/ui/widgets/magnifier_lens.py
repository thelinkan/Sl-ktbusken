"""Förstoringsglas för diagramvyerna.

MagnifierLens är en rund yta som följer musen över diagrammets viewport och
visar scenen runt markören i en fast zoomnivå. Den fungerar i alla tre
diagramvyer eftersom den ritar om scenen direkt och inte beror på någon vy.

Zoomnivån är absolut: 100 % visar scenen i dess egen skala oavsett hur mycket
diagrammet är inzoomat eller utzoomat. Storleken anges i bildpunkter och
påverkas inte av diagrammets zoom.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QCursor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsView, QWidget

from slaktbusken.persistence.app_settings_io import (
    DEFAULT_MAGNIFIER_SIZE,
    DEFAULT_MAGNIFIER_ZOOM,
    MAGNIFIER_SIZE_FACTORS,
    MAGNIFIER_ZOOM_LEVELS,
)
from slaktbusken.ui.views.ancestry_view import _V_GAP

#: Typisk höjd på en personruta i anvyn (bildpunkter vid 100 %).
_TYPICAL_BOX_HEIGHT = 90.0

#: Antal personer som ska rymmas ovanför varandra i generationen näst äldst
#: i anvyn (grundstorleken "normal").
_PERSONS_IN_LENS = 3

#: I anvyn är avståndet mellan personer i generationen näst äldst två
#: rutplatser (en rutplats är rutans höjd plus mellanrum).
_SLOTS_PER_PERSON_NEXT_TO_OLDEST = 2

#: Diameter i bildpunkter för storleken "normal": tre personer i generationen
#: näst äldst i anvyn vid 100 % zoom (två avstånd plus en rutahöjd).
NORMAL_DIAMETER = int(
    (_PERSONS_IN_LENS - 1)
    * _SLOTS_PER_PERSON_NEXT_TO_OLDEST
    * (_TYPICAL_BOX_HEIGHT + _V_GAP)
    + _TYPICAL_BOX_HEIGHT
)

_RING_WIDTH = 3
_RING_COLOR = QColor(60, 60, 60)
_RING_HIGHLIGHT = QColor(255, 255, 255, 160)


def lens_diameter(size: str) -> int:
    """Return the lens diameter in pixels for a size key.

    Args:
        size: "large", "normal" or "small". Unknown values give "normal".
    """
    factor = MAGNIFIER_SIZE_FACTORS.get(size, MAGNIFIER_SIZE_FACTORS["normal"])
    return int(round(NORMAL_DIAMETER * factor))


class MagnifierLens(QWidget):
    """A circular magnifying glass that follows the mouse over a view.

    The lens is a child of the view's viewport and is transparent to mouse
    events, so clicking, dragging and zooming in the diagram work as usual.
    """

    def __init__(self, view: QGraphicsView) -> None:
        """Create the lens (hidden and inactive) for *view*.

        Args:
            view: The graphics view whose scene is magnified.
        """
        super().__init__(view.viewport())
        self._view = view
        self._active = False
        self._zoom_percent = DEFAULT_MAGNIFIER_ZOOM
        self._size_key = DEFAULT_MAGNIFIER_SIZE
        self._diameter = lens_diameter(self._size_key)
        self._center = QPoint(0, 0)

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hide()
        self._apply_size()

        # Keep the content current when the scene or the view changes.
        view.scene().changed.connect(self._refresh)
        view.horizontalScrollBar().valueChanged.connect(self._refresh)
        view.verticalScrollBar().valueChanged.connect(self._refresh)
        zoom_signal = getattr(view, "zoom_changed", None)
        if zoom_signal is not None:
            zoom_signal.connect(self._refresh)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    @property
    def is_active(self) -> bool:
        """Whether the magnifying glass is switched on."""
        return self._active

    @property
    def zoom_percent(self) -> int:
        """Zoom level of the lens in percent."""
        return self._zoom_percent

    @property
    def size_key(self) -> str:
        """Size key of the lens: "large", "normal" or "small"."""
        return self._size_key

    @property
    def diameter(self) -> int:
        """Diameter of the magnified circle in pixels."""
        return self._diameter

    def set_active(self, active: bool) -> None:
        """Switch the magnifying glass on or off."""
        if active == self._active:
            return
        self._active = active
        viewport = self._view.viewport()
        if active:
            viewport.setMouseTracking(True)
            viewport.installEventFilter(self)
            local = viewport.mapFromGlobal(QCursor.pos())
            if viewport.rect().contains(local):
                self._move_to(local)
                self.show()
                self.raise_()
        else:
            viewport.removeEventFilter(self)
            self.hide()

    def set_zoom_percent(self, percent: int) -> None:
        """Set the lens zoom level (one of ``MAGNIFIER_ZOOM_LEVELS``).

        Values that are not a valid level are replaced by the default.
        """
        if isinstance(percent, bool) or percent not in MAGNIFIER_ZOOM_LEVELS:
            percent = DEFAULT_MAGNIFIER_ZOOM
        self._zoom_percent = int(percent)
        self.update()

    def set_size(self, size: str) -> None:
        """Set the lens size: "large", "normal" or "small"."""
        if size not in MAGNIFIER_SIZE_FACTORS:
            size = DEFAULT_MAGNIFIER_SIZE
        self._size_key = size
        self._diameter = lens_diameter(size)
        self._apply_size()
        self.update()

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------

    def _effective_diameter(self) -> int:
        """Diameter limited to the viewport so the lens is never cut off."""
        viewport = self._view.viewport()
        limit = max(40, min(viewport.width(), viewport.height()) - 2 * _RING_WIDTH)
        return min(self._diameter, limit)

    def _apply_size(self) -> None:
        side = self._effective_diameter() + 2 * _RING_WIDTH
        self.setFixedSize(side, side)
        self._move_to(self._center)

    def _move_to(self, viewport_pos: QPoint) -> None:
        """Center the lens on *viewport_pos* (viewport coordinates)."""
        self._center = QPoint(viewport_pos)
        half = self.width() // 2
        self.move(viewport_pos.x() - half, viewport_pos.y() - half)

    def _refresh(self, *_args) -> None:
        if self.isVisible():
            self.update()

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Follow the mouse over the viewport; never consumes events."""
        if watched is self._view.viewport() and self._active:
            kind = event.type()
            if kind in (QEvent.Type.MouseMove, QEvent.Type.Enter):
                if kind == QEvent.Type.MouseMove:
                    pos = event.position().toPoint()
                else:
                    pos = self._view.viewport().mapFromGlobal(QCursor.pos())
                # The size depends on the viewport, so refresh it when needed.
                if self.width() != self._effective_diameter() + 2 * _RING_WIDTH:
                    self._apply_size()
                self._move_to(pos)
                if not self.isVisible():
                    self.show()
                self.raise_()
                self.update()
            elif kind == QEvent.Type.Leave:
                self.hide()
        return False

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Draw the scene around the cursor, magnified, inside a circle."""
        scene = self._view.scene()
        if scene is None:
            return
        diameter = self._effective_diameter()
        circle = QRectF(_RING_WIDTH, _RING_WIDTH, diameter, diameter)
        path = QPainterPath()
        path.addEllipse(circle)

        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )

        # Background first, in case the scene has no background brush.
        background = scene.backgroundBrush()
        if background.style() == Qt.BrushStyle.NoBrush:
            background = QBrush(self._view.palette().base())
        painter.fillPath(path, background)

        scale = self._zoom_percent / 100.0
        center = self._view.mapToScene(self._center)
        side = diameter / scale
        source = QRectF(
            center.x() - side / 2.0, center.y() - side / 2.0, side, side
        )
        painter.save()
        painter.setClipPath(path)
        scene.render(painter, circle, source, Qt.AspectRatioMode.IgnoreAspectRatio)
        painter.restore()

        # Ring around the lens.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_RING_COLOR, _RING_WIDTH))
        painter.drawEllipse(circle)
        painter.setPen(QPen(_RING_HIGHLIGHT, 1))
        painter.drawEllipse(circle.adjusted(-1.5, -1.5, 1.5, 1.5))
        painter.end()
