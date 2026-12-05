"""Person box graphics item for diagram views.

Renders a person's information in a configurable box within the
QGraphicsScene. Which fields are displayed is controlled by a
PersonBoxConfig instance from settings_io.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import TYPE_CHECKING, Iterator, Optional

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsSceneHoverEvent,
    QGraphicsSceneMouseEvent,
    QStyleOptionGraphicsItem,
    QToolTip,
    QWidget,
)

from slaktbusken.services.residence_query import swedish_sort_key
from slaktbusken.ui.icons.icon_registry import icon_registry
from slaktbusken.ui.widgets.research_indicator import (
    indicator_color,
    indicator_state,
    indicator_tooltip,
)
from slaktbusken.ui.widgets.research_marker import research_icon

if TYPE_CHECKING:
    from slaktbusken.model.name_parser import ParsedGivenName
    from slaktbusken.persistence.settings_io import PersonBoxConfig

# Default box dimensions
_BOX_WIDTH = 240.0
_BOX_HEIGHT_MIN = 50.0
_LINE_HEIGHT = 16.0
_PADDING = 8.0
_RESEARCH_ICON_SIZE = 14.0
_CORNER_RADIUS = 4.0
_CANDIDATE_ICON_SIZE = 14.0
_CANDIDATE_ICON_GAP = 2.0
#: Hover time before the candidate tooltip appears (Requirement 18.5).
CANDIDATE_TOOLTIP_DELAY_MS = 500
_GENDER_ICON_SIZE = 14.0
_EVENT_ICON_SIZE = 12.0
_EVENT_ICON_GAP = 2.0

# Photo and icon sizes
_PHOTO_SIZE = 40.0
_PHOTO_GAP = 8.0
_DNA_LOGO_SIZE = 16.0
_MULTIPLE_NAMES_ICON_SIZE = 14.0

# Limits
_MAX_DNA_LOGOS = 5
#: Clusters named on the card; the rest are counted as "+N fler" and listed
#: in the tooltip.
_MAX_CLUSTERS = 5
_CAUSE_OF_DEATH_MAX_LEN = 50
_CLUSTER_ICON_SIZE = 12.0
_CLUSTER_SEPARATOR = ", "

# Colours
_BG_COLOR = QColor(255, 255, 255)
_BORDER_COLOR = QColor(80, 80, 80)
_SELECTED_BORDER_COLOR = QColor(0, 120, 215)
_ANCESTOR_BORDER_COLOR = QColor(0xC0, 0x39, 0x2B)
_DESCENDANT_BORDER_COLOR = QColor(0x27, 0xAE, 0x60)
_MAIN_PERSON_BORDER_COLOR = QColor(0xF3, 0x9C, 0x12)
_TEXT_COLOR = QColor(30, 30, 30)
_LABEL_COLOR = QColor(100, 100, 100)
_MULTI_NAMES_COLOR = QColor("#2980B9")  # Blue marker for multiple names

#: Below this level of detail (on-screen scale, 1.0 = 100%) box text is too
#: small to read, so boxes are painted as outlines with a grey bar per text
#: line instead. The diagram view shows its magnifier below the same zoom.
SIMPLIFIED_LOD = 0.4


_full_detail_depth = 0
_lens_depth = 0

# Fonts for boxes inside the magnifier: name and years only, larger than the
# normal 9 pt so they read well at the lens's reduced scale. They shrink to fit
# a box that is too low for both lines.
_LENS_NAME_POINT_SIZE = 13
_LENS_YEARS_POINT_SIZE = 11
_YEAR_RE = re.compile(r"\b(\d{3,4})\b")


@contextmanager
def lens_detail() -> Iterator[None]:
    """Paint person boxes as name + years in larger text (inside the magnifier)."""
    global _lens_depth
    _lens_depth += 1
    try:
        yield
    finally:
        _lens_depth -= 1


def _year_of(date_text: Optional[str]) -> Optional[str]:
    """The first 3-4 digit year in a formatted date, or None."""
    if not date_text:
        return None
    match = _YEAR_RE.search(date_text)
    return match.group(1) if match else None


def lifespan_text(birth_date: Optional[str], death_date: Optional[str]) -> str:
    """Years for a box summary: "1900–1975", "1900–" (no death), "1900–?"
    (death without a known year), "–1975", or "" when nothing is known."""
    birth = _year_of(birth_date) or ""
    if death_date:
        death = _year_of(death_date) or "?"
    else:
        death = ""
    if not birth and death in ("", "?"):
        return ""
    return f"{birth}–{death}"


@contextmanager
def full_detail() -> Iterator[None]:
    """Paint boxes with full content regardless of scale (e.g. when printing)."""
    global _full_detail_depth
    _full_detail_depth += 1
    try:
        yield
    finally:
        _full_detail_depth -= 1


def is_simplified(painter: QPainter) -> bool:
    """Whether items painted with *painter* are too small to show their text."""
    if _full_detail_depth:
        return False
    transform = painter.worldTransform()
    if not isinstance(transform, QTransform):  # e.g. a test double
        return False
    lod = QStyleOptionGraphicsItem.levelOfDetailFromTransform(transform)
    return lod < SIMPLIFIED_LOD

#: Candidate indicator colours (blue: confirmed, orange: possible, grey: history/rejected).
CANDIDATE_COLOURS = {"blue": "#1E6FD9", "orange": "#E67E22", "grey": "#8A8A8A"}

_candidate_icon_cache: dict[tuple[str, int], QPixmap] = {}


def candidate_icon(colour: str, size: int = 14) -> QPixmap:
    """Return the two-person silhouette used by the candidate indicator.

    Distinct from the magnifying glass of the research marker and from the
    teal "=" circle of the Shared_Person marker.
    """
    key = (colour, size)
    cached = _candidate_icon_cache.get(key)
    if cached is not None:
        return cached
    scale = 4
    big = size * scale
    pixmap = QPixmap(big, big)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(CANDIDATE_COLOURS.get(colour, colour)))
    r = big * 0.17
    for cx in (big * 0.30, big * 0.70):
        painter.drawEllipse(QRectF(cx - r, big * 0.12, 2 * r, 2 * r))
        painter.drawRoundedRect(QRectF(cx - big * 0.22, big * 0.52, big * 0.44, big * 0.36), r, r)
    painter.end()
    result = pixmap.scaled(
        size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    _candidate_icon_cache[key] = result
    return result


class PersonBoxItem(QGraphicsItem):
    """A graphics item displaying a person's configured fields.

    Renders a rectangular box with a subset of person data fields
    as determined by the PersonBoxConfig. Supports visual selection
    highlighting and click/double-click interactions.

    Args:
        person_id: The unique ID of the person.
        display_data: Dictionary of field values to render. Keys
            correspond to PersonBoxConfig field names; values are
            the display strings (or None if no data).
        config: PersonBoxConfig controlling which fields are shown.
        parent: Optional parent QGraphicsItem.
    """

    def __init__(
        self,
        person_id: str,
        display_data: dict[str, Optional[str]],
        config: PersonBoxConfig,
        parent: Optional[QGraphicsItem] = None,
    ) -> None:
        """Initialise the person box item.

        Args:
            person_id: The unique ID of the person.
            display_data: Dictionary mapping field names to display values.
            config: PersonBoxConfig determining visible fields.
            parent: Optional parent graphics item.
        """
        super().__init__(parent)
        self._person_id = person_id
        self._display_data = display_data
        self._config = config
        self._selected = False
        self._is_ancestor: bool = bool(display_data.get("is_ancestor"))
        self._is_descendant: bool = bool(display_data.get("is_descendant"))
        self._is_main_person: bool = bool(display_data.get("is_main_person"))
        self._lines: list[str] = []
        self._line_event_types: list[Optional[str]] = []
        self._cluster_line_start: int = 0

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self._candidate_timer: Optional[QTimer] = None
        self._candidate_hover_pos = None
        self._build_lines()

    @property
    def person_id(self) -> str:
        """The person ID associated with this box."""
        return self._person_id

    @property
    def box_height(self) -> float:
        """The rendered height of this box."""
        return max(
            _BOX_HEIGHT_MIN,
            len(self._lines) * _LINE_HEIGHT + 2 * _PADDING,
        )

    @property
    def is_selected(self) -> bool:
        """Whether this box is visually selected."""
        return self._selected

    @property
    def is_ancestor(self) -> bool:
        """Whether this person is marked as a direct ancestor."""
        return self._is_ancestor

    @property
    def is_descendant(self) -> bool:
        """Whether this person is marked as a direct descendant."""
        return self._is_descendant

    @property
    def is_main_person(self) -> bool:
        """Whether this person is the main/root person of the project."""
        return self._is_main_person

    def set_selected(self, selected: bool) -> None:
        """Set the visual selection state.

        Args:
            selected: True to show selection highlight.
        """
        self._selected = selected
        self.update()

    def _zoomed_out_pen(self) -> QPen:
        """Border for zoomed-out drawing: only selection and main person coloured.

        Ancestor/descendant marking would turn a whole antavla (all ancestors)
        red, so those boxes get the ordinary border here.
        """
        if self._selected:
            return QPen(_SELECTED_BORDER_COLOR, 2.5)
        if self._is_main_person:
            return QPen(_MAIN_PERSON_BORDER_COLOR, 2.5)
        return QPen(_BORDER_COLOR, 1.0)

    def _paint_lens_summary(self, painter: QPainter, rect: QRectF) -> None:
        """Paint the box inside the magnifier: name and years in larger text.

        Every box is drawn at the same slim height (the minimum box height),
        centred on the real box so connection lines (attached at mid-height)
        still meet it. The text is left-aligned, vertically centred, and
        shrinks to fit if needed.
        """
        slim_height = min(rect.height(), _BOX_HEIGHT_MIN)
        rect = QRectF(
            rect.left(),
            rect.top() + (rect.height() - slim_height) / 2,
            rect.width(),
            slim_height,
        )
        painter.setPen(self._zoomed_out_pen())
        painter.setBrush(QBrush(_BG_COLOR))
        painter.drawRoundedRect(rect, _CORNER_RADIUS, _CORNER_RADIUS)

        name = (self._display_data.get("name") or "").strip() or "(okänd)"
        years = lifespan_text(
            self._display_data.get("birth_date"), self._display_data.get("death_date")
        )
        inner = rect.adjusted(_PADDING, _PADDING / 2, -_PADDING, -_PADDING / 2)

        name_size, years_size = _LENS_NAME_POINT_SIZE, _LENS_YEARS_POINT_SIZE
        while True:
            name_font = QFont("Segoe UI", name_size, QFont.Weight.Bold)
            years_font = QFont("Segoe UI", years_size)
            name_h = QFontMetrics(name_font).height()
            years_h = QFontMetrics(years_font).height() if years else 0
            if name_h + years_h <= inner.height() or name_size <= 7:
                break
            name_size -= 1
            years_size = max(6, years_size - 1)

        top = inner.top() + (inner.height() - name_h - years_h) / 2
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        painter.setFont(name_font)
        painter.setPen(QPen(_TEXT_COLOR))
        elided = QFontMetrics(name_font).elidedText(
            name, Qt.TextElideMode.ElideRight, int(inner.width())
        )
        painter.drawText(QRectF(inner.left(), top, inner.width(), name_h), align, elided)

        if years:
            painter.setFont(years_font)
            painter.setPen(QPen(_LABEL_COLOR))
            painter.drawText(
                QRectF(inner.left(), top + name_h, inner.width(), years_h), align, years
            )

    def _paint_simplified(self, painter: QPainter, rect: QRectF) -> None:
        """Paint the box zoomed far out: outline plus a bar per text line.

        Each bar is as long as its line's text would be, so the box keeps its
        shape without unreadable text. Only the selection and the main person
        keep their border colour; ancestor/descendant marking would turn a whole
        antavla (all ancestors) red.
        """
        painter.setPen(self._zoomed_out_pen())
        painter.setBrush(QBrush(_BG_COLOR))
        painter.drawRoundedRect(rect, _CORNER_RADIUS, _CORNER_RADIUS)

        name_metrics = QFontMetrics(QFont("Segoe UI", 9, QFont.Weight.Bold))
        text_metrics = QFontMetrics(QFont("Segoe UI", 9))
        text_x = _PADDING + self._get_photo_text_offset()
        available = _BOX_WIDTH - text_x - _PADDING
        bar_height = _LINE_HEIGHT * 0.2
        painter.setPen(Qt.PenStyle.NoPen)
        for i, line in enumerate(self._lines):
            if i >= self._cluster_line_start:
                break
            if not line.strip():
                continue
            metrics = name_metrics if i == 0 else text_metrics
            width = min(available, metrics.horizontalAdvance(line))
            y = _PADDING + i * _LINE_HEIGHT + (_LINE_HEIGHT - bar_height) / 2
            painter.setBrush(QBrush(_TEXT_COLOR if i == 0 else _LABEL_COLOR))
            painter.drawRect(QRectF(text_x, y, width, bar_height))

    def boundingRect(self) -> QRectF:
        """Return the bounding rectangle of this item.

        Returns:
            The bounding rect encompassing the box and border.
        """
        height = self.box_height
        # Extra pixel for pen width
        return QRectF(-1, -1, _BOX_WIDTH + 2, height + 2)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: Optional[QWidget] = None,
    ) -> None:
        """Paint the person box.

        Renders the box background, border (highlighted if selected),
        and configured content fields. Fields with no data are omitted
        per Req 20.4. The name line renders the tilltalsnamn (if any)
        with an underline decoration.

        Args:
            painter: The QPainter to draw with.
            option: Style options (unused).
            widget: The widget being painted on (unused).
        """
        height = self.box_height
        rect = QRectF(0, 0, _BOX_WIDTH, height)

        # Background
        painter.setBrush(QBrush(_BG_COLOR))

        # Border
        if self._selected:
            pen = QPen(_SELECTED_BORDER_COLOR, 2.5)
        elif self._is_main_person:
            pen = QPen(_MAIN_PERSON_BORDER_COLOR, 2.5)
        elif self._is_ancestor:
            pen = QPen(_ANCESTOR_BORDER_COLOR, 2.0)
        elif self._is_descendant:
            pen = QPen(_DESCENDANT_BORDER_COLOR, 2.0)
        else:
            pen = QPen(_BORDER_COLOR, 1.0)

        if _lens_depth:
            self._paint_lens_summary(painter, rect)
            return

        if is_simplified(painter):
            self._paint_simplified(painter, rect)
            return

        painter.setPen(pen)
        painter.drawRoundedRect(rect, _CORNER_RADIUS, _CORNER_RADIUS)

        # Gender icon in top-right corner (Req 2.2, 2.4)
        sex = self._display_data.get("sex")
        if sex:
            gender_pixmap = icon_registry.get_gender_icon(sex)
            if not gender_pixmap.isNull():
                icon_x = _BOX_WIDTH - _GENDER_ICON_SIZE - _PADDING / 2
                icon_y = _PADDING / 2
                icon_rect = QRectF(
                    icon_x, icon_y, _GENDER_ICON_SIZE, _GENDER_ICON_SIZE
                )
                painter.drawPixmap(icon_rect.toRect(), gender_pixmap)

        # Multiple names indicator in top-left corner (Req 1.1, 1.2, 1.4)
        self._paint_multiple_names_icon(painter)

        # Profile photo (Req 4.1, 4.6)
        self._paint_profile_photo(painter)

        # Compute text x-offset for profile photo (Req 4.2, 4.3, 4.4)
        photo_offset = self._get_photo_text_offset()

        # Text content
        font = QFont("Segoe UI", 9)
        painter.setFont(font)
        painter.setPen(QPen(_TEXT_COLOR))

        y = _PADDING + _LINE_HEIGHT * 0.8
        for i, line in enumerate(self._lines):
            # Skip cluster placeholder lines — rendered by _paint_cluster_lines
            if i >= self._cluster_line_start:
                break
            if i == 0:
                # Name line in bold — with optional tilltalsnamn underline
                self._paint_name_line(painter, y, photo_offset)
            else:
                # Set text color — red for age over 100, otherwise label color
                if (
                    self._age_line_index is not None
                    and i == self._age_line_index
                    and self._age_over_100
                ):
                    painter.setPen(QPen(QColor(200, 0, 0)))
                else:
                    painter.setPen(QPen(_LABEL_COLOR))
                # Check if this line has an associated event icon
                event_type = (
                    self._line_event_types[i]
                    if i < len(self._line_event_types)
                    else None
                )
                text_x = _PADDING + photo_offset
                if event_type:
                    event_pixmap = icon_registry.get_event_icon(event_type)
                    if not event_pixmap.isNull():
                        icon_y = y - _LINE_HEIGHT * 0.8 + (_LINE_HEIGHT - _EVENT_ICON_SIZE) / 2
                        icon_rect = QRectF(
                            _PADDING + photo_offset, icon_y,
                            _EVENT_ICON_SIZE, _EVENT_ICON_SIZE,
                        )
                        painter.drawPixmap(icon_rect.toRect(), event_pixmap)
                        text_x = _PADDING + photo_offset + _EVENT_ICON_SIZE + _EVENT_ICON_GAP
                available_width = _BOX_WIDTH - text_x - _PADDING
                fm = QFontMetrics(painter.font())
                elided_line = fm.elidedText(
                    line,
                    Qt.TextElideMode.ElideRight,
                    int(available_width),
                )
                painter.drawText(
                    QRectF(
                        text_x,
                        y - _LINE_HEIGHT * 0.8,
                        available_width,
                        _LINE_HEIGHT,
                    ),
                    Qt.AlignmentFlag.AlignLeft,
                    elided_line,
                )
                painter.setPen(QPen(_TEXT_COLOR))
            y += _LINE_HEIGHT

        # Cluster names (Req 7.1–7.6)
        self._paint_cluster_lines(painter)

        # DNA company logos in bottom-right corner (Req 2.1–2.6)
        self._paint_dna_logos(painter)

        # Compact research indicator in the top-right corner
        self._paint_research_indicator(painter)

        # Candidate indicator immediately left of it (same row, no overlap)
        self._paint_candidate_indicator(painter)

    # ------------------------------------------------------------------
    # Research indicator
    # ------------------------------------------------------------------

    def _research_indicator(self) -> Optional[tuple[QRectF, str, str]]:
        """Return ``(hit rect, colour, tooltip)`` for the research dot, or None.

        None when the diagram setting is off or the person has no research case
        linked directly. Occupies no text row: it is a small dot in the corner.
        """
        if not getattr(self._config, "research", False):
            return None
        counts = self._display_data.get("research_counts")
        if counts is None:
            return None
        color = indicator_color(indicator_state(counts))
        if color is None:
            return None
        # Directly under the gender icon in the top-right corner.
        rect = QRectF(
            _BOX_WIDTH - _GENDER_ICON_SIZE - _PADDING / 2,
            _PADDING / 2 + _GENDER_ICON_SIZE + 2,
            _RESEARCH_ICON_SIZE,
            _RESEARCH_ICON_SIZE,
        )
        return (rect, color, indicator_tooltip(counts))

    @staticmethod
    def _research_hit_rect(rect: QRectF) -> QRectF:
        """Hit rectangle of the research marker; stops 1 px short of the candidate one."""
        return rect.adjusted(-1, -3, 3, 3)

    # ------------------------------------------------------------------
    # Candidate indicator
    #
    # Placement (top-right corner area, no text row, box size unchanged):
    #   gender icon   y 4..18   x 222..236
    #   research      y 20..34  x 222..236
    #   candidate     y 20..34  x 206..220  (left of the research marker)
    #   Shared_Person marker (comparison window) top row, x 182..200, so it
    #   never collides with these; the indicators are painted on the box itself
    #   (below any child item such as that marker) and never hide it.
    # ------------------------------------------------------------------

    def _candidate_indicator(self) -> Optional[tuple[QRectF, str, object]]:
        """Return ``(hit rect, colour, tooltip callable)`` or None.

        None when the diagram setting is off or the person's colour is none.
        """
        if not getattr(self._config, "merge_candidates", False):
            return None
        state = self._display_data.get("candidate_state")
        if not state or state.get("colour") not in CANDIDATE_COLOURS:
            return None
        research_x = _BOX_WIDTH - _GENDER_ICON_SIZE - _PADDING / 2
        rect = QRectF(
            research_x - _CANDIDATE_ICON_GAP - _CANDIDATE_ICON_SIZE,
            _PADDING / 2 + _GENDER_ICON_SIZE + 2,
            _CANDIDATE_ICON_SIZE,
            _CANDIDATE_ICON_SIZE,
        )
        return (rect, state["colour"], state.get("tooltip"))

    def _candidate_hit_rect(self) -> Optional[QRectF]:
        indicator = self._candidate_indicator()
        if indicator is None:
            return None
        return indicator[0].adjusted(-3, -3, 0, 3)

    def _paint_candidate_indicator(self, painter: QPainter) -> None:
        indicator = self._candidate_indicator()
        if indicator is None:
            return
        rect, colour, _tooltip = indicator
        painter.drawPixmap(rect.toRect(), candidate_icon(colour, int(_CANDIDATE_ICON_SIZE)))

    def _candidate_tooltip_text(self) -> str:
        indicator = self._candidate_indicator()
        if indicator is None or indicator[2] is None:
            return ""
        return "\n".join(indicator[2]())

    def _start_candidate_tooltip(self, screen_pos) -> None:
        self._candidate_hover_pos = screen_pos
        if self._candidate_timer is None:
            timer = QTimer()
            timer.setSingleShot(True)
            timer.setInterval(CANDIDATE_TOOLTIP_DELAY_MS)
            timer.timeout.connect(self._show_candidate_tooltip)
            self._candidate_timer = timer
        if not self._candidate_timer.isActive():
            self._candidate_timer.start()

    def _stop_candidate_tooltip(self) -> None:
        if self._candidate_timer is not None:
            self._candidate_timer.stop()

    def _show_candidate_tooltip(self) -> None:
        text = self._candidate_tooltip_text()
        if text and self._candidate_hover_pos is not None:
            QToolTip.showText(self._candidate_hover_pos, text)

    def _paint_research_indicator(self, painter: QPainter) -> None:
        """Paint the magnifying glass (orange: open research, grey: all closed)."""
        indicator = self._research_indicator()
        if indicator is None:
            return
        rect, color, _tooltip = indicator
        painter.drawPixmap(rect.toRect(), research_icon(color, int(_RESEARCH_ICON_SIZE)))

    def _paint_multiple_names_icon(self, painter: QPainter) -> None:
        """Paint the multiple-names indicator to the left of the name line.

        Draws a bold blue "≡" character (matching the personlista style)
        vertically centered on the name line. When a profile photo is
        visible, the indicator is placed just after the photo area;
        otherwise it appears at x = _PADDING / 2.
        The name line is shifted right by _MULTIPLE_NAMES_ICON_SIZE
        to make room. This indicator is always shown regardless of
        PersonBoxConfig toggles (Req 1.4).

        Args:
            painter: The QPainter to draw with.
        """
        if not self._display_data.get("has_multiple_names"):
            return

        painter.save()
        painter.setPen(QPen(_MULTI_NAMES_COLOR))
        font = QFont("Segoe UI", 8)
        font.setBold(True)
        painter.setFont(font)
        # Position vertically centered on the name line (first line)
        name_line_top = _PADDING
        # Place after photo if photo is visible, otherwise at left edge
        photo_offset = self._get_photo_text_offset()
        icon_x = _PADDING + photo_offset if photo_offset > 0 else _PADDING / 2
        marker_rect = QRectF(
            icon_x, name_line_top,
            _MULTIPLE_NAMES_ICON_SIZE, _LINE_HEIGHT,
        )
        painter.drawText(marker_rect, Qt.AlignmentFlag.AlignCenter, "≡")
        painter.restore()

    def _get_photo_text_offset(self) -> float:
        """Compute the horizontal text offset when a profile photo is present.

        Returns 48.0 (photo width + gap) when photo config is enabled AND
        a valid profile_photo pixmap exists. Otherwise returns 0.0, meaning
        text uses normal left padding (Req 4.2, 4.3, 4.4).

        Returns:
            The x-offset in pixels to add to text positions.
        """
        if not self._config.photo:
            return 0.0
        photo: QPixmap | None = self._display_data.get("profile_photo")
        if photo is None or photo.isNull():
            return 0.0
        return _PHOTO_SIZE + _PHOTO_GAP

    def _paint_profile_photo(self, painter: QPainter) -> None:
        """Paint the profile photo thumbnail on the left side of the card.

        Draws the pre-scaled pixmap centered within a 40×40 area at
        (_PADDING, _PADDING). The source image is scaled to fit within
        40×40 preserving aspect ratio. If no valid photo is available,
        nothing is drawn and no space is reserved (Req 4.1, 4.3, 4.4, 4.6).

        Args:
            painter: The QPainter to draw with.
        """
        if not self._config.photo:
            return
        photo: QPixmap | None = self._display_data.get("profile_photo")
        if photo is None or photo.isNull():
            return

        # Scale to fit within _PHOTO_SIZE x _PHOTO_SIZE preserving aspect ratio
        scaled = photo.scaled(
            int(_PHOTO_SIZE),
            int(_PHOTO_SIZE),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

        # Center the scaled pixmap within the 40×40 area
        x_offset = (_PHOTO_SIZE - scaled.width()) / 2.0
        y_offset = (_PHOTO_SIZE - scaled.height()) / 2.0

        draw_x = _PADDING + x_offset
        draw_y = _PADDING + y_offset

        painter.drawPixmap(
            QRectF(draw_x, draw_y, scaled.width(), scaled.height()).toRect(),
            scaled,
        )

    def _paint_name_line(self, painter: QPainter, y: float, photo_offset: float = 0.0) -> None:
        """Paint the name line with selective underline for tilltalsnamn.

        If display_data contains a valid ParsedGivenName with a
        tilltalsnamn_index, draws each name part individually with
        the tilltalsnamn part underlined. Otherwise renders the name
        as a single string without underline (existing behaviour).

        Args:
            painter: The QPainter to draw with.
            y: The baseline y-coordinate for text rendering.
            photo_offset: Horizontal offset for profile photo (0 if no photo).
        """
        name_parsed: ParsedGivenName | None = self._display_data.get("name_parsed")

        bold_font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        painter.setPen(QPen(_TEXT_COLOR))

        # Shift name right when multiple-names marker is present
        name_x_start = _PADDING + photo_offset
        if self._display_data.get("has_multiple_names"):
            name_x_start = _PADDING + photo_offset + _MULTIPLE_NAMES_ICON_SIZE

        if (
            name_parsed is not None
            and name_parsed.tilltalsnamn_index is not None
            and name_parsed.parts
            and 0 <= name_parsed.tilltalsnamn_index < len(name_parsed.parts)
        ):
            # Draw name parts individually with selective underline
            fm = QFontMetrics(bold_font)
            x = name_x_start
            space_width = fm.horizontalAdvance(" ")

            for idx, part in enumerate(name_parsed.parts):
                if idx == name_parsed.tilltalsnamn_index:
                    # Underline the tilltalsnamn part
                    underline_font = QFont(bold_font)
                    underline_font.setUnderline(True)
                    painter.setFont(underline_font)
                else:
                    bold_font.setUnderline(False)
                    painter.setFont(bold_font)

                painter.drawText(
                    x,
                    y,
                    part,
                )
                part_width = fm.horizontalAdvance(part)
                x += part_width + space_width

            # Draw surname (if present) after the given name parts
            # The full name line includes the surname after the given display string
            bold_font.setUnderline(False)
            painter.setFont(bold_font)
            name_line = self._lines[0] if self._lines else ""
            given_display = name_parsed.display_string
            if name_line.startswith(given_display) and len(name_line) > len(given_display):
                surname_part = name_line[len(given_display):].lstrip()
                if surname_part:
                    painter.drawText(x, y, surname_part)
        else:
            # No tilltalsnamn marker — render name line normally (no underline)
            painter.setFont(bold_font)
            name_text = self._lines[0] if self._lines else ""
            painter.drawText(
                QRectF(
                    name_x_start,
                    y - _LINE_HEIGHT * 0.8,
                    _BOX_WIDTH - name_x_start - _PADDING,
                    _LINE_HEIGHT,
                ),
                Qt.AlignmentFlag.AlignLeft,
                name_text,
            )

        # Restore regular font for subsequent lines
        regular_font = QFont("Segoe UI", 9)
        painter.setFont(regular_font)

    def _paint_dna_logos(self, painter: QPainter) -> None:
        """Paint DNA company logos in the bottom-right corner of the card.

        Draws up to 5 company logos (16×16) horizontally, ordered
        alphabetically by company name from left to right. For companies
        without a logo pixmap, a 2-character text placeholder is rendered
        on a light gray background (Req 2.1, 2.2, 2.3, 2.4, 2.5, 2.6).

        Does nothing when the dna_info config toggle is disabled or when
        there are no DNA profiles for this person.

        Args:
            painter: The QPainter to draw with.
        """
        if not self._config.dna_info:
            return

        dna_companies: list[dict] | None = self._display_data.get("dna_companies")
        if not dna_companies:
            return

        # Limit to max 5 logos
        logos = dna_companies[:_MAX_DNA_LOGOS]
        n = len(logos)

        # Calculate positions: right-aligned in bottom-right corner
        gap = 2.0
        total_width = n * _DNA_LOGO_SIZE + (n - 1) * gap
        start_x = _BOX_WIDTH - _PADDING / 2 - total_width
        y = self.box_height - _DNA_LOGO_SIZE - _PADDING / 2

        painter.save()
        for i, company in enumerate(logos):
            x = start_x + i * (_DNA_LOGO_SIZE + gap)
            logo_rect = QRectF(x, y, _DNA_LOGO_SIZE, _DNA_LOGO_SIZE)

            logo: QPixmap | None = company.get("logo")
            if logo is not None and not logo.isNull():
                painter.drawPixmap(logo_rect.toRect(), logo)
            else:
                # Text placeholder: first 2 characters on light gray background
                painter.setBrush(QBrush(QColor(220, 220, 220)))
                painter.setPen(QPen(QColor(120, 120, 120), 0.5))
                painter.drawRoundedRect(logo_rect, 2.0, 2.0)

                name = company.get("name", "??")
                placeholder_text = name[:2]
                placeholder_font = QFont("Segoe UI", 7)
                painter.setFont(placeholder_font)
                painter.setPen(QPen(QColor(60, 60, 60)))
                painter.drawText(
                    logo_rect,
                    Qt.AlignmentFlag.AlignCenter,
                    placeholder_text,
                )
        painter.restore()

    def _sorted_clusters(self) -> list[dict]:
        """The person's clusters in Swedish alphabetical order, or [] when hidden."""
        if not self._config.clusters:
            return []
        clusters: list[dict] | None = self._display_data.get("clusters")
        if not clusters:
            return []
        return sorted(clusters, key=lambda c: swedish_sort_key(c.get("name", "") or ""))

    @staticmethod
    def _cluster_color(cluster: dict) -> QColor:
        color_str: str | None = cluster.get("color")
        if color_str:
            color = QColor(color_str)
            if color.isValid():
                return color
        return _LABEL_COLOR

    def _cluster_text_x(self) -> float:
        """Left edge of the cluster names: after the photo offset and the icon."""
        return _PADDING + self._get_photo_text_offset() + _CLUSTER_ICON_SIZE + _EVENT_ICON_GAP

    def _cluster_layout(self) -> list[list[tuple[float, str, QColor]]]:
        """The cluster names laid out as comma-separated text in rows.

        Returns one list per row of ``(x offset, text, colour)`` pieces, the x
        offset measured from :meth:`_cluster_text_x`. At most ``_MAX_CLUSTERS``
        names are shown, each in its own colour; the separators are in the label
        colour; a name too long for a row is elided. When there are more
        clusters, ``+N fler`` closes the text. Names wrap to a new row when the
        next one does not fit, the comma staying at the end of the row before.
        """
        clusters = self._sorted_clusters()
        if not clusters:
            return []

        fm = QFontMetrics(QFont("Segoe UI", 9))
        available = _BOX_WIDTH - self._cluster_text_x() - _PADDING
        comma_w = fm.horizontalAdvance(",")
        separator_w = fm.horizontalAdvance(_CLUSTER_SEPARATOR)
        space_w = fm.horizontalAdvance(" ")

        visible = clusters[:_MAX_CLUSTERS]
        tokens: list[tuple[str, QColor]] = []
        for cluster in visible:
            name = cluster.get("name", "") or ""
            elided = fm.elidedText(
                name, Qt.TextElideMode.ElideRight, int(max(available - comma_w, 1))
            )
            tokens.append((elided, self._cluster_color(cluster)))
        overflow = len(clusters) - len(visible)

        rows: list[list[tuple[float, str, QColor]]] = [[]]
        x = 0.0
        for index, (text, color) in enumerate(tokens):
            width = fm.horizontalAdvance(text)
            if index > 0:
                # A name that is followed by another needs room for its comma
                # too, in case the next one wraps and leaves the comma here.
                trailing = comma_w if index < len(tokens) - 1 else 0
                if x + separator_w + width + trailing <= available:
                    rows[-1].append((x, _CLUSTER_SEPARATOR, _LABEL_COLOR))
                    x += separator_w
                else:
                    rows[-1].append((x, ",", _LABEL_COLOR))
                    rows.append([])
                    x = 0.0
            rows[-1].append((x, text, color))
            x += width

        if overflow > 0:
            text = f"+{overflow} fler"
            width = fm.horizontalAdvance(text)
            if x + space_w + width <= available:
                rows[-1].append((x + space_w, text, _LABEL_COLOR))
            else:
                rows.append([(0.0, text, _LABEL_COLOR)])
        return rows

    def _cluster_area(self) -> Optional[QRectF]:
        """The rectangle the cluster rows occupy (icon included), or None."""
        rows = self._cluster_layout()
        if not rows:
            return None
        top = _PADDING + self._cluster_line_start * _LINE_HEIGHT
        left = _PADDING + self._get_photo_text_offset()
        return QRectF(left, top, _BOX_WIDTH - left - _PADDING, len(rows) * _LINE_HEIGHT)

    def cluster_tooltip_text(self) -> str:
        """Tooltip for the cluster rows: every cluster, one per line."""
        clusters = self._sorted_clusters()
        if not clusters:
            return ""
        names = [c.get("name", "") or "" for c in clusters]
        return f"Kluster ({len(names)}):\n" + "\n".join(names)

    def _paint_cluster_lines(self, painter: QPainter) -> None:
        """Paint the cluster icon and the comma-separated cluster names.

        Draws a cluster icon in front of the first row, then the rows from
        :meth:`_cluster_layout`: each name in its cluster colour (or the label
        colour when it has none), the separators and ``+N fler`` in the label
        colour. Does nothing when the clusters toggle is off or the person
        belongs to no cluster.

        Args:
            painter: The QPainter to draw with.
        """
        rows = self._cluster_layout()
        if not rows:
            return

        top = _PADDING + self._cluster_line_start * _LINE_HEIGHT
        icon_left = _PADDING + self._get_photo_text_offset()
        icon = icon_registry.get_cluster_icon(int(_CLUSTER_ICON_SIZE))
        if not icon.isNull():
            icon_rect = QRectF(
                icon_left,
                top + (_LINE_HEIGHT - _CLUSTER_ICON_SIZE) / 2,
                _CLUSTER_ICON_SIZE,
                _CLUSTER_ICON_SIZE,
            )
            painter.drawPixmap(icon_rect.toRect(), icon)

        font = QFont("Segoe UI", 9)
        painter.setFont(font)
        text_x = self._cluster_text_x()
        available = _BOX_WIDTH - text_x - _PADDING
        for row_index, row in enumerate(rows):
            row_top = top + row_index * _LINE_HEIGHT
            for x, text, color in row:
                painter.setPen(QPen(color))
                painter.drawText(
                    QRectF(text_x + x, row_top, available - x, _LINE_HEIGHT),
                    Qt.AlignmentFlag.AlignLeft,
                    text,
                )

        # Restore text color
        painter.setPen(QPen(_TEXT_COLOR))
    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        """Handle mouse press for selection.

        Args:
            event: The mouse press event.
        """
        if event.button() == Qt.MouseButton.LeftButton:
            # A click on the research dot opens the person's research and leaves
            # selection and navigation as they were (Requirement 16.3, 16.4).
            # The candidate indicator is checked first; a click on one marker
            # never triggers the other (Requirement 18.10).
            hit = self._candidate_hit_rect()
            if hit is not None and hit.contains(event.pos()):
                from slaktbusken.ui.merge.merge_gateway import get_merge_gateway

                gateway = get_merge_gateway()
                state = self._display_data.get("candidate_state") or {}
                if gateway is not None:
                    if state.get("kind") == "history":
                        gateway.open_history(self._person_id)
                    else:
                        gateway.open_register(self._person_id)
                event.accept()
                return
            indicator = self._research_indicator()
            if indicator is not None and self._research_hit_rect(indicator[0]).contains(event.pos()):
                from slaktbusken.ui.research_gateway import get_research_gateway

                gateway = get_research_gateway()
                if gateway is not None:
                    gateway.show_research_for_entity(
                        "person", self._person_id, person_filter=self._person_id
                    )
                event.accept()
                return
            # Selection is managed by the scene/panel
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        """Handle double-click for editing.

        Args:
            event: The mouse double-click event.
        """
        if event.button() == Qt.MouseButton.LeftButton:
            # Edit signal is emitted via the scene/panel
            pass
        super().mouseDoubleClickEvent(event)

    def hoverMoveEvent(self, event: QGraphicsSceneHoverEvent) -> None:
        """Show names tooltip when hovering over the multiple-names indicator.

        Args:
            event: The hover move event.
        """
        hit = self._candidate_hit_rect()
        if hit is not None and hit.contains(event.pos()):
            self._start_candidate_tooltip(event.screenPos())
            return
        self._stop_candidate_tooltip()
        research = self._research_indicator()
        if research is not None and self._research_hit_rect(research[0]).contains(event.pos()):
            QToolTip.showText(event.screenPos(), research[2])
            return
        if self._display_data.get("has_multiple_names"):
            # Match the indicator position from _paint_multiple_names_icon
            photo_offset = self._get_photo_text_offset()
            icon_x = _PADDING + photo_offset if photo_offset > 0 else _PADDING / 2
            marker_rect = QRectF(
                icon_x, _PADDING,
                _MULTIPLE_NAMES_ICON_SIZE, _LINE_HEIGHT,
            )
            if marker_rect.contains(event.pos()):
                tooltip = self._display_data.get("names_tooltip", "")
                if tooltip:
                    screen_pos = event.screenPos()
                    QToolTip.showText(screen_pos, tooltip)
                    return
        cluster_area = self._cluster_area()
        if cluster_area is not None and cluster_area.contains(event.pos()):
            QToolTip.showText(event.screenPos(), self.cluster_tooltip_text())
            return
        QToolTip.hideText()
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event: QGraphicsSceneHoverEvent) -> None:
        """Hide tooltip when leaving the item.

        Args:
            event: The hover leave event.
        """
        self._stop_candidate_tooltip()
        QToolTip.hideText()
        super().hoverLeaveEvent(event)

    def _build_lines(self) -> None:
        """Build the list of display lines from config and data.

        Only includes fields that are both enabled in config and
        have non-None/non-empty data (Req 20.4).
        Also builds a parallel list of event type strings for icon
        rendering (None for lines without an event icon).

        Date and place are combined on the same line when both are
        available (e.g. "f. 1953-03-29, Stockholm").
        """
        self._lines = []
        self._line_event_types = []

        # Mapping from field names to event type strings for icon lookup
        _FIELD_EVENT_TYPE_MAP: dict[str, str] = {
            "birth_date": "birth",
            "death_date": "death",
            "marriage_date": "marriage",
        }

        # Date fields paired with their corresponding place fields
        _DATE_PLACE_PAIRS: dict[str, str] = {
            "birth_date": "birth_place",
            "death_date": "death_place",
            "marriage_date": "marriage_place",
        }

        # Fields that are handled as part of a date line (skip standalone)
        _PLACE_FIELDS = {"birth_place", "death_place", "marriage_place"}

        # Ordered fields and their display labels
        field_order: list[tuple[str, str]] = [
            ("name", ""),
            ("birth_date", "f. "),
            ("birth_place", "fp. "),
            ("death_date", "d. "),
            ("death_place", "dp. "),
            ("cause_of_death", "Dödsorsak: "),
            ("marriage_date", "g. "),
            ("marriage_place", "gp. "),
            ("occupation", "Yrke: "),
            ("dna_info", "DNA: "),
            ("notes", "Ant: "),
        ]

        for field_name, prefix in field_order:
            if not getattr(self._config, field_name, False):
                continue

            # Skip place fields — they're merged into the date line
            if field_name in _PLACE_FIELDS:
                continue

            value = self._display_data.get(field_name)
            if not value:
                continue

            if field_name == "name":
                self._lines.append(value)
                self._line_event_types.append(None)
            else:
                # Truncate cause_of_death if it exceeds max length (Req 6.4)
                if field_name == "cause_of_death" and len(value) > _CAUSE_OF_DEATH_MAX_LEN:
                    value = value[:_CAUSE_OF_DEATH_MAX_LEN] + "\u2026"

                # Append place to the date line if both are enabled and available
                line_text = f"{prefix}{value}"
                place_field = _DATE_PLACE_PAIRS.get(field_name)
                if place_field and getattr(self._config, place_field, False):
                    place_value = self._display_data.get(place_field)
                    if place_value:
                        line_text += f", {place_value}"

                self._lines.append(line_text)
                self._line_event_types.append(
                    _FIELD_EVENT_TYPE_MAP.get(field_name)
                )

        # If place is enabled but date is not, show place on its own line
        for place_field, place_prefix in [("birth_place", "fp. "), ("death_place", "dp. "), ("marriage_place", "gp. ")]:
            if not getattr(self._config, place_field, False):
                continue
            # Find the corresponding date field
            date_field = place_field.replace("_place", "_date")
            # Only show standalone if date is NOT enabled (otherwise it was merged)
            if getattr(self._config, date_field, False):
                continue
            place_value = self._display_data.get(place_field)
            if place_value:
                self._lines.append(f"{place_prefix}{place_value}")
                self._line_event_types.append(None)

        # Age line (if enabled and calculable)
        self._age_line_index: int | None = None
        self._age_over_100: bool = False
        if getattr(self._config, "age", False):
            age_text = self._display_data.get("age_text")
            if age_text:
                self._age_line_index = len(self._lines)
                self._age_over_100 = bool(self._display_data.get("age_over_100"))
                self._lines.append(age_text)
                self._line_event_types.append(None)

        # Ensure at least one line (fallback)
        if not self._lines:
            self._lines.append("(okänd)")
            self._line_event_types.append(None)

        # Track where cluster lines start for painting (Req 7.1–7.6)
        self._cluster_line_start = len(self._lines)

        # One placeholder line per row of the cluster layout, so the box height
        # accounts for them; the rows are painted by _paint_cluster_lines.
        for _row in self._cluster_layout():
            self._lines.append("")
            self._line_event_types.append(None)
