"""Person List Panel for Släktbusken.

Displays all persons in the project sorted alphabetically by surname then
given name, with filtering via an external FilterDialog (FilterModel and
FilterEvaluator). Supports toggle between showing all persons and a filtered
subset, single-click (set active person) and double-click (open edit window).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Sequence

from PySide6.QtCore import QEvent, QModelIndex, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QContextMenuEvent, QIcon, QPainter, QPen, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QProxyStyle,
    QStyle,
    QToolTip,
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from slaktbusken.app import Application

from slaktbusken.model.date_semantics import display_year, format_date_sv
from slaktbusken.model.event import Event
from slaktbusken.model.family import Family
from slaktbusken.model.name_parser import parse_given_name
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.residence import ResidenceFact
from slaktbusken.model.dna import DnaCluster, DnaCompany, DnaProfile
from slaktbusken.model.media import MediaItem
from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import FilterModel
from slaktbusken.model.research_case import is_pending
from slaktbusken.services.candidate_index import (
    BLUE as CANDIDATE_BLUE,
    GREY as CANDIDATE_GREY,
    NONE as CANDIDATE_NONE,
    ORANGE as CANDIDATE_ORANGE,
    CandidateIndex,
)
from slaktbusken.services.lineage_computer import LineageComputer
from slaktbusken.services.person_summary import PersonSummaryIndex
from slaktbusken.services.research_index import ResearchCaseCounts, ResearchIndex
from slaktbusken.ui.icons.icon_registry import icon_registry
from slaktbusken.ui.swedish_locale import format_residence_interval
from slaktbusken.ui.widgets.research_marker import research_icon
from slaktbusken.ui.widgets.research_indicator import (
    format_research_counts,
    indicator_color,
    indicator_state,
    indicator_tooltip,
    research_sort_key,
)

logger = logging.getLogger(__name__)

#: Index of the "Forskningsuppslag" column in the person list.
_RESEARCH_COLUMN = 10

#: Stable keys for the person list columns, in column order. Used to save
#: column widths; never shown to the user.
PERSON_LIST_COLUMN_KEYS: tuple[str, ...] = (
    "name",
    "birth_date",
    "birth_place",
    "death_date",
    "death_place",
    "title",
    "occupation",
    "clusters",
    "dna",
    "boende",
    "research",
)
_DEFAULT_NAME_WIDTH = 200
_MIN_COLUMN_WIDTH = 20
_MAX_COLUMN_WIDTH = 2000


@dataclass
class PersonDisplayInfo:
    """Pre-computed display information for a person.

    Attributes:
        person_id: The unique identifier of the person.
        given: Given name from the first name entry (clean, asterisk removed).
        surname: Surname from the first name entry.
        title: Person title (e.g. 'Fil.Dr') or empty string.
        birth_year: Birth year as string, or empty if unavailable.
        death_year: Death year as string, or empty if unavailable.
        marriage_year: Year from first marriage event, or empty if unavailable.
        event_types: Set of event types the person participates in.
        parish_names: Set of parish names associated with this person's events.
        cluster_names: Set of DNA cluster names (lowercase) the person belongs to.
        tilltalsnamn_index: Zero-based index of the tilltalsnamn part, or None.
        sex: Sex of the person ('M', 'F', or '').
        occupation: Person's occupation or empty string if not available.
        cluster_names_display: Comma-separated sorted cluster names for display.
        dna_company_ids: Company IDs that have DNA profiles for this person.
        name_count: Number of Name records associated with this person.
        all_names: All name records as (type, given, surname) tuples.
        is_ancestor: Whether this person is an ancestor of the main person.
        is_descendant: Whether this person is a descendant of the main person.
    """

    person_id: str
    given: str
    surname: str
    title: str
    birth_year: str
    death_year: str
    marriage_year: str
    event_types: set[str]
    parish_names: set[str]
    cluster_names: set[str] = field(default_factory=set)
    tilltalsnamn_index: int | None = None
    sex: str = ""
    occupation: str = ""
    cluster_names_display: str = ""
    dna_company_ids: list[str] = field(default_factory=list)
    name_count: int = 1
    all_names: list[tuple[str, str, str]] = field(default_factory=list)
    is_ancestor: bool = False
    is_descendant: bool = False
    birth_date: str = ""
    birth_place: str = ""
    death_date: str = ""
    death_place: str = ""
    residence_intervals: str = ""
    research_counts: ResearchCaseCounts = field(
        default_factory=lambda: ResearchCaseCounts(0, 0)
    )
    candidate_colour: str = "none"
    candidate_kind: str = ""  # "candidates", "history" or "" (no indicator)


def candidate_kind(candidate_index: CandidateIndex, person_id: str) -> str:
    """Return what a click on the candidate indicator opens.

    ``"candidates"`` when the person has at least one Merge_Candidate (open the
    register), ``"history"`` when the indicator is grey only because of
    Merge_History, ``""`` when no indicator is shown.
    """
    if candidate_index.colour(person_id) == CANDIDATE_NONE:
        return ""
    rel = candidate_index.relations(person_id)
    return "candidates" if rel.candidates else "history"


def extract_year(date_value_str: str) -> str:
    """Extract the year (first 4 characters) from an ISO date string.

    Args:
        date_value_str: An ISO 8601 date string (YYYY, YYYY-MM, or YYYY-MM-DD).

    Returns:
        The 4-digit year string, or empty string if input is too short.
    """
    if len(date_value_str) >= 4:
        return date_value_str[:4]
    return ""


def events_by_participant(events: list[Event]) -> dict[str, list[Event]]:
    """Each person's events in project order, built in one pass.

    An event appears once per person even when the person is listed twice.
    Passing a person's list to :func:`get_person_birth_death_years` (or the
    other per-person helpers) gives the same result as passing all events,
    without scanning every event for every person.
    """
    result: dict[str, list[Event]] = {}
    for event in events:
        seen: set[str] = set()
        for participant in event.participants:
            if participant.person_id not in seen:
                seen.add(participant.person_id)
                result.setdefault(participant.person_id, []).append(event)
    return result


def get_person_birth_death_years(
    person: Person,
    events: list[Event],
) -> tuple[str, str]:
    """Find birth and death years for a person from the event list.

    Args:
        person: The person to look up.
        events: All events in the project.

    Returns:
        Tuple of (birth_year, death_year) as strings.
        - A year string (e.g. "1845") if the event has a parseable year.
        - "?" if the event exists but has no parseable year.
        - "" if no such event exists for the person.
    """
    birth_year = ""
    death_year = ""
    has_birth_event = False
    has_death_event = False

    for event in events:
        for participant in event.participants:
            if participant.person_id == person.id:
                if event.type == "birth" and not has_birth_event:
                    has_birth_event = True
                    if event.date is not None:
                        birth_year = display_year(event.date) or ""
                    if not birth_year:
                        birth_year = "?"
                elif event.type == "death" and not has_death_event:
                    has_death_event = True
                    if event.date is not None:
                        death_year = display_year(event.date) or ""
                    if not death_year:
                        death_year = "?"
                break
        if has_birth_event and has_death_event:
            break
    return birth_year, death_year


def _get_person_birth_death_details(
    person: Person,
    events: list[Event],
    place_by_id: dict[str, Place],
) -> tuple[str, str, str, str]:
    """Extract full birth/death date and place name for a person.

    Args:
        person: The person to look up.
        events: All events in the project.
        place_by_id: Pre-built place lookup dict.

    Returns:
        Tuple of (birth_date, birth_place, death_date, death_place).
        Empty strings where data is unavailable.
    """
    birth_date = ""
    birth_place = ""
    death_date = ""
    death_place = ""
    for event in events:
        for participant in event.participants:
            if participant.person_id == person.id:
                if event.type == "birth" and not birth_date:
                    if event.date is not None:
                        birth_date = format_date_sv(event.date)
                    if event.place is not None:
                        place = place_by_id.get(event.place.place_id)
                        if place is not None:
                            birth_place = place.name
                elif event.type == "death" and not death_date:
                    if event.date is not None:
                        death_date = format_date_sv(event.date)
                    if event.place is not None:
                        place = place_by_id.get(event.place.place_id)
                        if place is not None:
                            death_place = place.name
                break
        if birth_date and death_date:
            break
    return birth_date, birth_place, death_date, death_place


def get_person_marriage_year(
    person: Person,
    events: list[Event],
    families: list[Family],
) -> str:
    """Find the first marriage year for a person.

    Looks through families the person belongs to, finds their event_ids,
    and checks for marriage events with dates.

    Args:
        person: The person to look up.
        events: All events in the project.
        families: All families in the project.

    Returns:
        The year of the first marriage event, or empty string if not found.
    """
    return _marriage_year(
        person,
        events,
        [f for f in families if any(p.person_id == person.id for p in f.partners)],
        {e.id: e for e in events},
    )


def _marriage_year(
    person: Person,
    events: list[Event],
    person_families: list[Family],
    event_by_id: dict[str, Event],
) -> str:
    """get_person_marriage_year on prebuilt lookups.

    *person_families* are the families the person is a partner in, in project
    order; *events* may be the person's own events only (in project order),
    since an event without the person as participant is skipped anyway.
    """
    # Find all family event_ids for families this person is a partner in
    for family in person_families:
        for event_id in family.event_ids:
            event = event_by_id.get(event_id)
            if event and event.type == "marriage" and event.date:
                year = display_year(event.date) or ""
                if year:
                    return year

    # Also check events where the person is a direct participant in a marriage
    for event in events:
        if event.type == "marriage" and event.date:
            for participant in event.participants:
                if participant.person_id == person.id:
                    year = display_year(event.date) or ""
                    if year:
                        return year
    return ""


def get_person_event_types(
    person: Person,
    events: list[Event],
    families: list[Family],
) -> set[str]:
    """Get all event types a person participates in.

    Includes both direct participation and family events.

    Args:
        person: The person to look up.
        events: All events in the project.
        families: All families in the project.

    Returns:
        Set of event type strings.
    """
    return _event_types(
        person,
        events,
        [f for f in families if any(p.person_id == person.id for p in f.partners)],
        {e.id: e for e in events},
    )


def _event_types(
    person: Person,
    events: list[Event],
    person_families: list[Family],
    event_by_id: dict[str, Event],
) -> set[str]:
    """get_person_event_types on prebuilt lookups (see :func:`_marriage_year`)."""
    event_types: set[str] = set()

    # Direct participation
    for event in events:
        for participant in event.participants:
            if participant.person_id == person.id:
                event_types.add(event.type)
                break

    # Family events (person is a partner in the family)
    for family in person_families:
        for event_id in family.event_ids:
            event = event_by_id.get(event_id)
            if event:
                event_types.add(event.type)

    return event_types


def _parish_names(
    person: Person,
    events: list[Event],
    places: list[Place],
    place_by_id: dict[str, Place] | None = None,
) -> set[str]:
    """Get all parish names associated with a person's events.

    A person is associated with a parish if any of their events have a place_id
    that is either a parish directly or a sub-place (church, cemetery) whose
    parent_place_id references a parish.

    Args:
        person: The person to look up.
        events: All events in the project.
        places: All places in the project.

    Returns:
        Set of parish names (lowercase) associated with this person.
    """
    # Build place lookup (the caller may pass one built once for many persons)
    if place_by_id is None:
        place_by_id = {p.id: p for p in places}

    # Find all events this person participates in
    person_place_ids: set[str] = set()
    for event in events:
        if event.place is None:
            continue
        for participant in event.participants:
            if participant.person_id == person.id:
                person_place_ids.add(event.place.place_id)
                break

    # Resolve each place to its parish
    parish_names: set[str] = set()
    for place_id in person_place_ids:
        place = place_by_id.get(place_id)
        if place is None:
            continue
        if place.type == "parish":
            parish_names.add(place.name.lower())
        elif place.type in ("church", "cemetery") and place.parent_place_id:
            parent = place_by_id.get(place.parent_place_id)
            if parent and parent.type == "parish":
                parish_names.add(parent.name.lower())

    return parish_names


def get_person_cluster_names(
    person: Person,
    dna_clusters: list[DnaCluster],
) -> set[str]:
    """Get all DNA cluster names a person belongs to.

    Args:
        person: The person to look up.
        dna_clusters: All DNA clusters in the project.

    Returns:
        Set of cluster names (lowercase) the person is a member of.
    """
    names: set[str] = set()
    for cluster in dna_clusters:
        if person.id in cluster.person_ids:
            names.add(cluster.name.lower())
    return names


def build_person_display_list(
    persons: list[Person],
    events: list[Event],
    places: list[Place],
    families: list[Family] | None = None,
    dna_clusters: list[DnaCluster] | None = None,
    dna_profiles: list[DnaProfile] | None = None,
    dna_companies: list[DnaCompany] | None = None,
    ancestor_ids: set[str] | None = None,
    descendant_ids: set[str] | None = None,
    residences: list[ResidenceFact] | None = None,
    research_index: ResearchIndex | None = None,
    candidate_index: CandidateIndex | None = None,
) -> list[PersonDisplayInfo]:
    """Build a sorted list of person display info from project data.

    Sorted by surname (case-insensitive) then given name (case-insensitive).

    Args:
        persons: All persons in the project.
        events: All events in the project.
        places: All places in the project.
        families: All families in the project (optional for backward compat).
        dna_clusters: All DNA clusters in the project (optional).
        dna_profiles: All DNA profiles in the project (optional).
        dna_companies: All DNA companies in the project (optional).
        ancestor_ids: Set of person IDs that are ancestors of the main person (optional).
        descendant_ids: Set of person IDs that are descendants of the main person (optional).
        residences: All residence facts in the project (optional).
        research_index: Research lookups (optional). Without one, every person
            has zero research cases.

    Returns:
        Sorted list of PersonDisplayInfo items.
    """
    if families is None:
        families = []
    if dna_clusters is None:
        dna_clusters = []
    if dna_profiles is None:
        dna_profiles = []
    if dna_companies is None:
        dna_companies = []
    if ancestor_ids is None:
        ancestor_ids = set()
    if descendant_ids is None:
        descendant_ids = set()
    if residences is None:
        residences = []

    # Pre-build lookup: company_id -> company name for sorting
    company_name_by_id: dict[str, str] = {c.id: c.name for c in dna_companies}

    # Pre-build lookup: person_id -> list of company_ids from profiles
    person_company_ids: dict[str, set[str]] = {}
    for profile in dna_profiles:
        person_company_ids.setdefault(profile.person_id, set()).add(profile.company_id)

    # Pre-build place lookup for birth/death place resolution
    place_by_id: dict[str, Place] = {p.id: p for p in places}

    # Pre-build lookup: person_id -> list of ResidenceFacts for residence intervals
    person_residences: dict[str, list[ResidenceFact]] = {}
    for fact in residences:
        person_residences.setdefault(fact.person_id, []).append(fact)

    # One pass each over events and families for the whole list. The per-person
    # helpers used to scan every event (and rebuild an event lookup) for every
    # person, which made a refresh quadratic: about a minute and a half for
    # 3,500 persons and 16,600 events. Each person now gets their own events
    # and families, in project order, so the helpers give the same results.
    event_by_id: dict[str, Event] = {e.id: e for e in events}
    events_by_person = events_by_participant(events)
    families_by_partner: dict[str, list[Family]] = {}
    for family in families:
        seen: set[str] = set()
        for partner in family.partners:
            if partner.person_id not in seen:
                seen.add(partner.person_id)
                families_by_partner.setdefault(partner.person_id, []).append(family)

    display_list: list[PersonDisplayInfo] = []
    for person in persons:
        if not person.names:
            continue
        first_name = person.names[0]
        own_events = events_by_person.get(person.id, [])
        own_families = families_by_partner.get(person.id, [])
        birth_year, death_year = get_person_birth_death_years(person, own_events)
        birth_date, birth_place, death_date, death_place = _get_person_birth_death_details(
            person, own_events, place_by_id
        )
        marriage_year = _marriage_year(person, own_events, own_families, event_by_id)
        event_types = _event_types(person, own_events, own_families, event_by_id)
        parish_names = _parish_names(person, own_events, places, place_by_id)
        cluster_names = get_person_cluster_names(person, dna_clusters)

        # Parse given name to extract tilltalsnamn and clean display string
        given_display = first_name.given
        tilltalsnamn_index: int | None = None
        try:
            parsed = parse_given_name(first_name.given)
            given_display = parsed.display_string
            tilltalsnamn_index = parsed.tilltalsnamn_index
        except ValueError:
            # Multiple markers — fall back to raw given name, no tilltalsnamn
            given_display = first_name.given
            tilltalsnamn_index = None

        # Occupation
        occupation = person.occupation or ""

        # Cluster names display: original-case names sorted alphabetically
        person_cluster_names_display: list[str] = []
        for cluster in dna_clusters:
            if person.id in cluster.person_ids:
                person_cluster_names_display.append(cluster.name)
        person_cluster_names_display.sort(key=str.lower)
        cluster_names_display = ", ".join(person_cluster_names_display)

        # DNA company IDs: distinct company IDs sorted by company name, max 5
        raw_company_ids = person_company_ids.get(person.id, set())
        sorted_company_ids = sorted(
            raw_company_ids,
            key=lambda cid: company_name_by_id.get(cid, "").lower(),
        )[:5]

        # Name count and all names
        name_count = len(person.names)
        all_names = [(n.type, n.given, n.surname) for n in person.names]

        # Lineage flags
        is_ancestor = person.id in ancestor_ids
        is_descendant = person.id in descendant_ids

        # Residence intervals: render each fact's interval through the formatter
        # ordered by start.earliest, start.latest (absent first), then place name.
        facts = person_residences.get(person.id, [])
        residence_intervals = ""
        if facts:
            def _absent_first(val: str | None) -> tuple[int, str]:
                if val is None or val.strip() == "":
                    return (0, "")
                return (1, val)

            sorted_facts = sorted(
                facts,
                key=lambda f: (
                    _absent_first(f.start.earliest),
                    _absent_first(f.start.latest),
                    (place_by_id.get(f.place_id).name if place_by_id.get(f.place_id) else f.place_id),
                ),
            )
            residence_intervals = "; ".join(
                format_residence_interval(f.start, f.end) for f in sorted_facts
            )

        display_list.append(
            PersonDisplayInfo(
                person_id=person.id,
                given=given_display,
                surname=first_name.surname,
                title=person.title or "",
                birth_year=birth_year,
                death_year=death_year,
                marriage_year=marriage_year,
                event_types=event_types,
                parish_names=parish_names,
                cluster_names=cluster_names,
                tilltalsnamn_index=tilltalsnamn_index,
                sex=person.sex,
                occupation=occupation,
                cluster_names_display=cluster_names_display,
                dna_company_ids=sorted_company_ids,
                name_count=name_count,
                all_names=all_names,
                is_ancestor=is_ancestor,
                is_descendant=is_descendant,
                birth_date=birth_date,
                birth_place=birth_place,
                death_date=death_date,
                death_place=death_place,
                residence_intervals=residence_intervals,
                research_counts=(
                    research_index.counts_for_entity("person", person.id)
                    if research_index is not None
                    else ResearchCaseCounts(0, 0)
                ),
                candidate_colour=(
                    candidate_index.colour(person.id)
                    if candidate_index is not None
                    else "none"
                ),
                candidate_kind=(
                    candidate_kind(candidate_index, person.id)
                    if candidate_index is not None
                    else ""
                ),
            )
        )

    # Sort uses clean given name (asterisk marker already removed via name_parser)
    # so sort order is unaffected by the tilltalsnamn marker.
    display_list.sort(key=lambda p: (p.surname.lower(), p.given.lower()))
    return display_list


def format_names_tooltip(all_names: list[tuple[str, str, str]]) -> str:
    """Format the multiple-names tooltip text.

    Each name record is shown on one line as "typ: förnamn efternamn",
    with name types translated to Swedish. Omits empty components.

    Args:
        all_names: List of (type, given, surname) tuples.

    Returns:
        Multi-line tooltip text.
    """
    _NAME_TYPE_SV: dict[str, str] = {
        "birth": "Födelsenamn",
        "married": "Giftnamn",
        "adopted": "Adoptivnamn",
        "other": "Övrigt",
    }
    lines: list[str] = []
    for name_type, given, surname in all_names:
        parts: list[str] = []
        if given:
            parts.append(given)
        if surname:
            parts.append(surname)
        name_str = " ".join(parts)
        if name_type:
            type_label = _NAME_TYPE_SV.get(name_type, name_type)
            lines.append(f"{type_label}: {name_str}")
        else:
            lines.append(name_str)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Custom delegate for colored dot indicators
# ---------------------------------------------------------------------------

# Custom data roles for lineage flags
_ROLE_IS_ANCESTOR = Qt.ItemDataRole.UserRole + 1
_ROLE_IS_DESCENDANT = Qt.ItemDataRole.UserRole + 2
_ROLE_HAS_MULTI_NAMES = Qt.ItemDataRole.UserRole + 3
_ROLE_IS_MAIN_PERSON = Qt.ItemDataRole.UserRole + 4
_ROLE_DNA_COMPANY_IDS = Qt.ItemDataRole.UserRole + 10

_ANCESTOR_DOT_COLOR = QColor("#C0392B")
_DESCENDANT_DOT_COLOR = QColor("#27AE60")
_MAIN_PERSON_DOT_COLOR = QColor("#E67E22")  # Orange, matching main person frame
_MULTI_NAMES_COLOR = QColor("#2980B9")  # Blue marker for multiple names
_DOT_DIAMETER = 8


class _DotDelegate(QStyledItemDelegate):
    """Delegate for column 0 that draws colored ancestor/descendant dots and multi-names marker.

    Shifts the text rightward to make room for indicators between the icon and name.
    Indicators (left to right): multi-names marker, ancestor dot, descendant dot.
    """

    def _indicator_width(self, index: QModelIndex) -> int:
        """Calculate total pixel width needed for indicators."""
        width = 0
        has_multi = index.data(_ROLE_HAS_MULTI_NAMES) or False
        is_main = index.data(_ROLE_IS_MAIN_PERSON) or False
        is_ancestor = index.data(_ROLE_IS_ANCESTOR) or False
        is_descendant = index.data(_ROLE_IS_DESCENDANT) or False
        if has_multi:
            width += 14  # multi-names marker width + gap
        if is_main:
            width += _DOT_DIAMETER + 3
        if is_ancestor:
            width += _DOT_DIAMETER + 3
        if is_descendant:
            width += _DOT_DIAMETER + 3
        return width

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        """Paint the item with indicators between icon and text, text shifted right."""
        is_main = index.data(_ROLE_IS_MAIN_PERSON) or False
        is_ancestor = index.data(_ROLE_IS_ANCESTOR) or False
        is_descendant = index.data(_ROLE_IS_DESCENDANT) or False
        has_multi = index.data(_ROLE_HAS_MULTI_NAMES) or False

        indicator_w = self._indicator_width(index)

        if indicator_w > 0:
            self.initStyleOption(option, index)
            from PySide6.QtWidgets import QApplication
            style = option.widget.style() if option.widget else QApplication.style()

            # Save text for manual drawing; keep icon for style to draw
            text = option.text
            option.text = ""

            # Let style draw background + icon normally (this reliably renders the icon)
            style.drawControl(style.ControlElement.CE_ItemViewItem, option, painter, option.widget)

            # Calculate where the icon ends
            rect = option.rect
            icon_size = option.decorationSize
            if icon_size.width() <= 0:
                icon_size = QSize(20, 20)

            # Position for indicators: after icon area + gap
            x_offset = rect.left() + icon_size.width() + 6

            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

            # Multi-names marker: "≡" character in blue, drawn before dots
            if has_multi:
                painter.setPen(QPen(_MULTI_NAMES_COLOR))
                font = painter.font()
                font.setPointSize(10)
                font.setBold(True)
                painter.setFont(font)
                marker_rect = QRect(x_offset, rect.top(), 14, rect.height())
                painter.drawText(marker_rect, Qt.AlignmentFlag.AlignCenter, "≡")
                x_offset += 14

            # Main person dot (orange)
            dot_y = rect.top() + (rect.height() - _DOT_DIAMETER) // 2
            if is_main:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(_MAIN_PERSON_DOT_COLOR))
                painter.drawEllipse(x_offset, dot_y, _DOT_DIAMETER, _DOT_DIAMETER)
                x_offset += _DOT_DIAMETER + 3

            # Ancestor dot
            if is_ancestor:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(_ANCESTOR_DOT_COLOR))
                painter.drawEllipse(x_offset, dot_y, _DOT_DIAMETER, _DOT_DIAMETER)
                x_offset += _DOT_DIAMETER + 3

            # Descendant dot
            if is_descendant:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(_DESCENDANT_DOT_COLOR))
                painter.drawEllipse(x_offset, dot_y, _DOT_DIAMETER, _DOT_DIAMETER)
                x_offset += _DOT_DIAMETER + 3

            painter.restore()

            # Draw text after indicators
            text_left = x_offset + 2
            text_rect = QRect(text_left, rect.top(), rect.right() - text_left, rect.height())
            painter.save()
            if option.state & style.StateFlag.State_Selected:
                painter.setPen(QPen(option.palette.highlightedText().color()))
            else:
                painter.setPen(QPen(option.palette.text().color()))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
            painter.restore()
        else:
            # No indicators — use default rendering
            super().paint(painter, option, index)

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        """Return size hint accounting for indicator space."""
        size = super().sizeHint(option, index)
        extra = self._indicator_width(index)
        return QSize(size.width() + extra, max(size.height(), _DOT_DIAMETER + 4))


# ---------------------------------------------------------------------------
# DNA icon delegate
# ---------------------------------------------------------------------------

_DNA_ICON_SIZE = 16
_DNA_ICON_SPACING = 2


class _DnaIconDelegate(QStyledItemDelegate):
    """Delegate for column 8 that draws DNA company logo icons side-by-side."""

    def __init__(self, panel: "PersonListPanel") -> None:
        super().__init__(panel)
        self._panel = panel

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        """Paint DNA company icons horizontally, vertically centered."""
        # Let base class handle background, selection highlight, etc.
        # We call initStyleOption to get proper background painting.
        self.initStyleOption(option, index)
        option.text = ""
        from PySide6.QtWidgets import QApplication
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(style.ControlElement.CE_ItemViewItem, option, painter, option.widget)

        company_ids = index.data(_ROLE_DNA_COMPANY_IDS)
        if not company_ids:
            return

        company_by_id = getattr(self._panel, "_company_by_id", {})
        media_by_id = getattr(self._panel, "_media_by_id", {})

        painter.save()
        rect = option.rect
        x = rect.left() + 4
        y = rect.top() + (rect.height() - _DNA_ICON_SIZE) // 2

        for cid in company_ids:
            pixmap = self._panel._resolve_dna_icon_cached(
                cid, company_by_id, media_by_id
            )
            painter.drawPixmap(x, y, pixmap)
            x += _DNA_ICON_SIZE + _DNA_ICON_SPACING

        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        """Return width based on number of icons, height from row."""
        company_ids = index.data(_ROLE_DNA_COMPANY_IDS)
        n = len(company_ids) if company_ids else 0
        if n == 0:
            width = _DNA_ICON_SIZE
        else:
            width = n * _DNA_ICON_SIZE + (n - 1) * _DNA_ICON_SPACING + 8
        height = max(super().sizeHint(option, index).height(), _DNA_ICON_SIZE + 4)
        return QSize(width, height)


# ---------------------------------------------------------------------------
# Research / candidate column delegate
# ---------------------------------------------------------------------------

_ROLE_RESEARCH_COLOR = Qt.ItemDataRole.UserRole + 30
_ROLE_RESEARCH_TOOLTIP = Qt.ItemDataRole.UserRole + 31
_ROLE_CANDIDATE_COLOUR = Qt.ItemDataRole.UserRole + 32
_ROLE_CANDIDATE_KIND = Qt.ItemDataRole.UserRole + 33
_ROLE_CELL_PERSON_ID = Qt.ItemDataRole.UserRole + 34

_RESEARCH_GLYPH_SIZE = 16
_CANDIDATE_GLYPH_SIZE = 16
_CELL_MARGIN = 4
_GLYPH_GAP = 4

#: Candidate glyph colours. Distinct from the research glyph (orange #F39C12,
#: grey #9E9E9E) and the glyph is a two-person silhouette, not a magnifier.
CANDIDATE_GLYPH_COLOURS: dict[str, str] = {
    CANDIDATE_BLUE: "#1F5FBF",
    CANDIDATE_ORANGE: "#C0561A",
    CANDIDATE_GREY: "#6C7A89",
}

_candidate_glyph_cache: dict[tuple[str, int], QPixmap] = {}


def candidate_glyph(colour: str, size: int = _CANDIDATE_GLYPH_SIZE) -> QPixmap:
    """Return a two-person silhouette pixmap in the colour of ``colour``."""
    key = (colour, size)
    cached = _candidate_glyph_cache.get(key)
    if cached is not None:
        return cached
    scale = 4
    big = size * scale
    pixmap = QPixmap(big, big)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(CANDIDATE_GLYPH_COLOURS.get(colour, "#6C7A89")))
    head = big * 0.28
    for cx in (big * 0.30, big * 0.70):
        painter.drawEllipse(QPointF(cx, big * 0.30), head / 2, head / 2)
        painter.drawRoundedRect(
            QRectF(cx - big * 0.22, big * 0.52, big * 0.44, big * 0.38),
            big * 0.15,
            big * 0.15,
        )
    painter.end()
    result = pixmap.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    _candidate_glyph_cache[key] = result
    return result


class _TooltipDelayStyle(QProxyStyle):
    """Style that gives the indicator column its 500 ms tooltip wake-up delay."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):  # noqa: N802
        if hint == QStyle.StyleHint.SH_ToolTip_WakeUpDelay:
            return 500
        return super().styleHint(hint, option, widget, returnData)


class ResearchColumnDelegate(QStyledItemDelegate):
    """Delegate for the research column: research glyph left, candidate glyph right.

    The two glyphs have separate, non-overlapping hit rectangles. A click on the
    candidate glyph is consumed and never reaches the research handler.
    """

    research_indicator_clicked = Signal(str)  # person_id
    candidate_indicator_clicked = Signal(str, str)  # person_id, kind

    def __init__(self, parent=None, tooltip_provider=None) -> None:
        """
        Args:
            parent: Owner object.
            tooltip_provider: ``callable(person_id) -> str`` returning the
                candidate tooltip; called only when the user hovers.
        """
        super().__init__(parent)
        self._enabled = True
        self._tooltip_provider = tooltip_provider

    def set_enabled(self, enabled: bool) -> None:
        """Show or hide both indicators (the combined setting)."""
        self._enabled = bool(enabled)

    def is_enabled(self) -> bool:
        return self._enabled

    # -- geometry ---------------------------------------------------------

    @staticmethod
    def hit_rectangles(
        cell: QRect, text_width: int, has_research: bool, has_candidate: bool
    ) -> tuple[QRect, QRect]:
        """Return ``(research_rect, candidate_rect)``; a missing one is a null rect.

        The research rectangle covers glyph and "öppna/totalt" text at the left.
        The candidate rectangle is at the right edge but never starts before the
        research rectangle ends, so the two cannot overlap. Both stay inside the
        cell.
        """
        research = QRect()
        candidate = QRect()
        top = cell.top() + (cell.height() - _RESEARCH_GLYPH_SIZE) // 2
        left = cell.left() + _CELL_MARGIN
        if has_research:
            width = _RESEARCH_GLYPH_SIZE + (_GLYPH_GAP + text_width if text_width else 0)
            research = QRect(left, top, width, _RESEARCH_GLYPH_SIZE)
        if has_candidate:
            x = cell.right() - _CELL_MARGIN - _CANDIDATE_GLYPH_SIZE + 1
            if has_research:
                x = max(x, research.right() + 1 + _GLYPH_GAP)
            candidate = QRect(x, top, _CANDIDATE_GLYPH_SIZE, _CANDIDATE_GLYPH_SIZE)
            candidate = candidate.intersected(cell)
            if candidate.width() <= 0:
                candidate = QRect()
        if not research.isNull():
            research = research.intersected(cell)
            if not candidate.isNull() and research.intersects(candidate):
                research.setRight(candidate.left() - 1)
        return research, candidate

    def _rects_for(self, option, index) -> tuple[QRect, QRect]:
        if not self._enabled:
            return QRect(), QRect()
        has_research = bool(index.data(_ROLE_RESEARCH_COLOR))
        has_candidate = bool(index.data(_ROLE_CANDIDATE_COLOUR)) and (
            index.data(_ROLE_CANDIDATE_COLOUR) != CANDIDATE_NONE
        )
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        text_width = option.fontMetrics.horizontalAdvance(text) if text else 0
        return self.hit_rectangles(option.rect, text_width, has_research, has_candidate)

    # -- painting ---------------------------------------------------------

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.icon = QIcon()
        opt.features &= ~QStyleOptionViewItem.ViewItemFeature.HasDecoration
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        if not self._enabled:
            return

        research_rect, candidate_rect = self._rects_for(option, index)
        painter.save()
        painter.setClipRect(option.rect)
        if not research_rect.isNull():
            colour = index.data(_ROLE_RESEARCH_COLOR)
            painter.drawPixmap(
                research_rect.left(),
                research_rect.top(),
                research_icon(colour, _RESEARCH_GLYPH_SIZE),
            )
            text = index.data(Qt.ItemDataRole.DisplayRole) or ""
            if text:
                painter.setPen(QColor(colour))
                text_rect = QRect(
                    research_rect.left() + _RESEARCH_GLYPH_SIZE + _GLYPH_GAP,
                    option.rect.top(),
                    max(0, research_rect.width() - _RESEARCH_GLYPH_SIZE - _GLYPH_GAP),
                    option.rect.height(),
                )
                painter.drawText(
                    text_rect,
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                    text,
                )
        if not candidate_rect.isNull():
            painter.drawPixmap(
                candidate_rect.left(),
                candidate_rect.top(),
                candidate_glyph(index.data(_ROLE_CANDIDATE_COLOUR), _CANDIDATE_GLYPH_SIZE),
            )
        painter.restore()

    # -- events -----------------------------------------------------------

    def helpEvent(self, event, view, option, index) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.ToolTip and index.isValid() and self._enabled:
            research_rect, candidate_rect = self._rects_for(option, index)
            pos = event.pos()
            text = ""
            if not candidate_rect.isNull() and candidate_rect.contains(pos):
                person_id = index.data(_ROLE_CELL_PERSON_ID)
                if self._tooltip_provider is not None and person_id:
                    text = self._tooltip_provider(person_id)
            elif not research_rect.isNull() and research_rect.contains(pos):
                text = index.data(_ROLE_RESEARCH_TOOLTIP) or ""
            if text:
                QToolTip.showText(event.globalPos(), text, view)
            else:
                QToolTip.hideText()
            return True
        return super().helpEvent(event, view, option, index)

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802
        if (
            self._enabled
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
        ):
            person_id = index.data(_ROLE_CELL_PERSON_ID)
            if person_id:
                research_rect, candidate_rect = self._rects_for(option, index)
                pos = event.position().toPoint()
                if not candidate_rect.isNull() and candidate_rect.contains(pos):
                    self.candidate_indicator_clicked.emit(
                        person_id, index.data(_ROLE_CANDIDATE_KIND) or "candidates"
                    )
                    return True
                if not research_rect.isNull() and research_rect.contains(pos):
                    self.research_indicator_clicked.emit(person_id)
                    return True
        return super().editorEvent(event, model, option, index)


# ---------------------------------------------------------------------------
# Qt Widget
# ---------------------------------------------------------------------------


def rows_after_right_click(
    selected_rows: Sequence[int], clicked_row: Optional[int]
) -> list[int]:
    """Pure rule: the selected rows after a right-click on ``clicked_row``.

    ``None`` (empty space) gives no rows, a click inside the selection keeps
    it unchanged (Req 8.14) and a click outside selects only the clicked row
    (Req 8.15).
    """
    if clicked_row is None:
        return []
    if clicked_row in selected_rows:
        return list(selected_rows)
    return [clicked_row]


class _PersonTreeWidget(QTreeWidget):
    """Person tree with right-click handling that keeps a multi-selection."""

    #: Emitted with the local position and whether the menu came from the keyboard.
    person_context_requested = Signal(QPoint, bool)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        """Keep the selection when right-clicking inside it (Req 8.14)."""
        if event.button() == Qt.MouseButton.RightButton:
            item = self.itemAt(event.position().toPoint())
            if item is not None and item.isSelected():
                event.accept()
                return
        super().mousePressEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 - Qt override
        """Report the menu request without touching selection or current item."""
        keyboard = event.reason() == QContextMenuEvent.Reason.Keyboard
        self.person_context_requested.emit(event.pos(), keyboard)
        event.accept()


class PersonListPanel(QWidget):
    """Panel showing a filterable, sorted list of all persons in the project.

    Emits signals when the user selects (single-click) or edits (double-click)
    a person. Provides a toggle button to switch between showing all persons
    and a filtered subset, plus a button to open the FilterDialog.

    Signals:
        person_selected: Emitted with person_id on single-click.
        person_edit_requested: Emitted with person_id on double-click.
    """

    _FULL_HEADERS = ["Namn", "Födelsedatum", "Födelseort", "Dödsdatum", "Dödsort", "Titel", "Yrke", "Kluster", "DNA", "Boende", "Forskningsuppslag"]

    person_selected = Signal(str)
    person_edit_requested = Signal(str)
    context_menu_action = Signal(str, str)  # action_type, person_id
    compare_requested = Signal(list)  # ordered person ids
    mark_candidates_requested = Signal(list)  # ordered person ids
    person_count_changed = Signal(int, object)  # total, filtered_count_or_None

    def __init__(self, app: "Application", parent: Optional[QWidget] = None) -> None:
        """Initialise the PersonListPanel.

        Args:
            app: The Application instance providing project data.
            parent: Optional parent widget.
        """
        super().__init__(parent)
        self._app = app
        self._display_list: list[PersonDisplayInfo] = []
        self._filtered_list: list[PersonDisplayInfo] = []
        self._applied_filter_model: FilterModel = FilterModel()
        self._showing_filtered = False
        self._filter_dialog: Optional[object] = None
        self._ancestor_ids: set[str] = set()
        self._descendant_ids: set[str] = set()
        self._lineage_main_person_id: str | None = None
        self._compact_mode: bool = False
        self._syncing_from_diagram: bool = False
        self._refreshing: bool = False
        self._person_list_config = None  # Will be set via apply_person_list_config
        self._research_sort: str | None = None  # None, "desc" or "asc"
        self._candidate_index: CandidateIndex | None = None
        self._summary_index: PersonSummaryIndex | None = None
        self._merge_remove: object | None = None
        self._merge_gateway_connected: object | None = None

        self._setup_ui()
        self._connect_signals()
        self._connect_merge_sources()

    def _setup_ui(self) -> None:
        """Build the panel UI: toggle + filter button + tree widget with columns."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Title
        title_label = QLabel("Personlista")
        title_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        layout.addWidget(title_label)

        # Button row: toggle + filter button
        button_row = QHBoxLayout()

        self._toggle_button = QPushButton("Visa filtrerade")
        self._toggle_button.setCheckable(True)
        button_row.addWidget(self._toggle_button)

        self._filter_button = QPushButton("Filter...")
        button_row.addWidget(self._filter_button)

        button_row.addStretch()
        layout.addLayout(button_row)

        # Person list as QTreeWidget with columns
        # Columns: 0=Namn, 1=Födelsedatum, 2=Födelseort, 3=Dödsdatum, 4=Dödsort,
        #          5=Titel, 6=Yrke, 7=Kluster, 8=DNA, 9=Boende, 10=Forskningsuppslag
        self._tree_widget = _PersonTreeWidget()
        self._tree_widget.setHeaderLabels(
            ["Namn", "Födelsedatum", "Födelseort", "Dödsdatum", "Dödsort", "Titel", "Yrke", "Kluster", "DNA", "Boende", "Forskningsuppslag"]
        )
        self._tree_widget.setIconSize(QSize(20, 20))
        self._tree_widget.setRootIsDecorated(False)
        self._tree_widget.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self._tree_widget.setContextMenuPolicy(
            Qt.ContextMenuPolicy.DefaultContextMenu
        )
        self._tree_widget.setIndentation(0)
        self._tree_widget.setUniformRowHeights(True)
        self._tree_widget.setAlternatingRowColors(True)

        # Custom delegate for colored dot indicators in column 0
        self._dot_delegate = _DotDelegate(self._tree_widget)
        self._tree_widget.setItemDelegateForColumn(0, self._dot_delegate)

        # Custom delegate for DNA company icons in column 8
        self._dna_delegate = _DnaIconDelegate(self)
        self._tree_widget.setItemDelegateForColumn(8, self._dna_delegate)

        # Research glyph and candidate indicator in column 10
        self._research_delegate = ResearchColumnDelegate(
            self, tooltip_provider=self._candidate_tooltip
        )
        self._tree_widget.setItemDelegateForColumn(
            _RESEARCH_COLUMN, self._research_delegate
        )
        self._research_delegate.research_indicator_clicked.connect(
            self._on_research_indicator_clicked
        )
        self._research_delegate.candidate_indicator_clicked.connect(
            self._on_candidate_indicator_clicked
        )
        # 500 ms tooltip wake-up delay (viewport only, so the header is untouched)
        self._tooltip_style = _TooltipDelayStyle()
        self._tree_widget.viewport().setStyle(self._tooltip_style)

        # Configure header
        header = self._tree_widget.header()
        header.setStretchLastSection(False)
        # Namn is the column that matters most, so it gets a generous fixed
        # default instead of whatever width is left over; when the columns do
        # not fit, the list scrolls sideways.
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(8, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(9, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(10, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(0, _DEFAULT_NAME_WIDTH)
        header.resizeSection(1, 90)
        header.resizeSection(2, 90)
        header.resizeSection(3, 90)
        header.resizeSection(4, 90)
        header.resizeSection(5, 60)
        header.resizeSection(6, 70)
        header.resizeSection(7, 70)
        header.resizeSection(8, 70)
        header.resizeSection(9, 120)
        header.resizeSection(10, 110)
        # Only the research column is sorted from the header; it sorts the data
        # (see _on_header_clicked), not the tree widget, so other columns keep
        # the alphabetical order.
        header.setSectionsClickable(True)
        header.sectionClicked.connect(self._on_header_clicked)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._show_column_visibility_menu)

        layout.addWidget(self._tree_widget)

        # No results message
        self._no_results_label = QLabel("Inga personer matchar filtret")
        self._no_results_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._no_results_label.setStyleSheet("color: gray; font-style: italic;")
        self._no_results_label.setVisible(False)
        layout.addWidget(self._no_results_label)

        # Apply saved column visibility settings on startup
        self._restore_column_visibility()
        # Apply the column widths saved when the program was last closed
        self._restore_column_widths()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Check panel width and toggle compact column mode accordingly."""
        super().resizeEvent(event)
        compact = self.width() < 350
        self._apply_compact_mode(compact)

    def _apply_compact_mode(self, compact: bool) -> None:
        """Switch between compact and full column header/padding modes.

        Args:
            compact: True to use truncated headers and reduced padding.
        """
        if compact == self._compact_mode:
            return
        self._compact_mode = compact

        if compact:
            headers = [
                (label[:4] + "\u2026") if len(label) > 4 else label
                for label in self._FULL_HEADERS
            ]
            self._tree_widget.setHeaderLabels(headers)
            self._tree_widget.setStyleSheet(
                "QTreeWidget::item { padding-left: 2px; padding-right: 2px; }"
            )
        else:
            self._tree_widget.setHeaderLabels(self._FULL_HEADERS)
            self._tree_widget.setStyleSheet(
                "QTreeWidget::item { padding-left: 6px; padding-right: 6px; }"
            )

    def _build_column_header(self) -> QWidget:
        """Legacy method — column header is now built into the QTreeWidget.

        Returns:
            An empty placeholder widget (not used).
        """
        return QWidget()

    def _show_column_visibility_menu(self, pos: QPoint) -> None:
        """Show context menu on tree header for toggling column visibility.

        Creates a QMenu with checkable actions for each configurable column.
        Toggling a column immediately updates visibility and persists the change.

        Args:
            pos: The local position of the right-click within the header.
        """
        menu = QMenu(self)

        # Read current visibility state
        settings = self._app.app_settings_service._settings
        visibility = settings.column_visibility

        # Födelsedatum (column 1)
        action_birth_date = QAction("Födelsedatum", menu)
        action_birth_date.setCheckable(True)
        action_birth_date.setChecked(visibility.birth_date if hasattr(visibility, 'birth_date') else True)
        action_birth_date.toggled.connect(
            lambda checked: self._on_column_visibility_changed("birth_date", checked)
        )
        menu.addAction(action_birth_date)

        # Födelseort (column 2)
        action_birth_place = QAction("Födelseort", menu)
        action_birth_place.setCheckable(True)
        action_birth_place.setChecked(visibility.birth_place if hasattr(visibility, 'birth_place') else True)
        action_birth_place.toggled.connect(
            lambda checked: self._on_column_visibility_changed("birth_place", checked)
        )
        menu.addAction(action_birth_place)

        # Dödsdatum (column 3)
        action_death_date = QAction("Dödsdatum", menu)
        action_death_date.setCheckable(True)
        action_death_date.setChecked(visibility.death_date if hasattr(visibility, 'death_date') else True)
        action_death_date.toggled.connect(
            lambda checked: self._on_column_visibility_changed("death_date", checked)
        )
        menu.addAction(action_death_date)

        # Dödsort (column 4)
        action_death_place = QAction("Dödsort", menu)
        action_death_place.setCheckable(True)
        action_death_place.setChecked(visibility.death_place if hasattr(visibility, 'death_place') else True)
        action_death_place.toggled.connect(
            lambda checked: self._on_column_visibility_changed("death_place", checked)
        )
        menu.addAction(action_death_place)

        # Titel (column 5)
        action_titel = QAction("Titel", menu)
        action_titel.setCheckable(True)
        action_titel.setChecked(visibility.titel)
        action_titel.toggled.connect(
            lambda checked: self._on_column_visibility_changed("titel", checked)
        )
        menu.addAction(action_titel)

        # Yrke (column 6)
        action_yrke = QAction("Yrke", menu)
        action_yrke.setCheckable(True)
        action_yrke.setChecked(visibility.yrke)
        action_yrke.toggled.connect(
            lambda checked: self._on_column_visibility_changed("yrke", checked)
        )
        menu.addAction(action_yrke)

        # Kluster (column 7)
        action_kluster = QAction("Kluster", menu)
        action_kluster.setCheckable(True)
        action_kluster.setChecked(visibility.kluster)
        action_kluster.toggled.connect(
            lambda checked: self._on_column_visibility_changed("kluster", checked)
        )
        menu.addAction(action_kluster)

        # DNA company (column 8)
        action_dna = QAction("DNA", menu)
        action_dna.setCheckable(True)
        action_dna.setChecked(visibility.dna_company)
        action_dna.toggled.connect(
            lambda checked: self._on_column_visibility_changed("dna_company", checked)
        )
        menu.addAction(action_dna)

        # Boende (column 9)
        action_boende = QAction("Boende", menu)
        action_boende.setCheckable(True)
        action_boende.setChecked(getattr(visibility, 'boende', False))
        action_boende.toggled.connect(
            lambda checked: self._on_column_visibility_changed("boende", checked)
        )
        menu.addAction(action_boende)

        # Forskningsuppslag och dubletter (column 10)
        action_research = QAction("Forskningsuppslag och dubletter", menu)
        action_research.setCheckable(True)
        action_research.setChecked(getattr(visibility, "research", True))
        action_research.toggled.connect(
            lambda checked: self._on_column_visibility_changed("research", checked)
        )
        menu.addAction(action_research)

        global_pos = self._tree_widget.header().mapToGlobal(pos)
        menu.exec(global_pos)

    def _on_column_visibility_changed(self, column: str, visible: bool) -> None:
        """Handle column visibility toggle and persist the change.

        Shows/hides the corresponding tree widget column and saves the
        new state to application settings.

        Args:
            column: The column identifier ('titel', 'yrke', 'kluster', 'dna_company').
            visible: Whether the column should be visible.
        """
        col_map = {
            "birth_date": 1, "birth_place": 2,
            "death_date": 3, "death_place": 4,
            "titel": 5, "yrke": 6, "kluster": 7, "dna_company": 8,
            "boende": 9, "research": 10,
        }
        col_index = col_map.get(column)
        if col_index is not None:
            self._tree_widget.setColumnHidden(col_index, not visible)

        # Persist the change. The person list configuration is kept in step so
        # the settings dialog and this menu never disagree.
        settings = self._app.app_settings_service._settings
        setattr(settings.column_visibility, column, visible)
        if column == "research":
            settings.person_list_config.research = visible
            if self._person_list_config is not None:
                self._person_list_config.research = visible
            self._research_delegate.set_enabled(visible)
        self._app.app_settings_service.save(settings)

    def save_column_widths(self) -> None:
        """Store the current column widths in the application settings.

        Called when the program closes. Hidden columns keep their previously
        saved width, so hiding a column does not forget how wide it was.
        """
        settings = self._app.app_settings_service._settings
        widths = dict(settings.person_list_column_widths)
        header = self._tree_widget.header()
        for index, key in enumerate(PERSON_LIST_COLUMN_KEYS):
            if header.isSectionHidden(index):
                continue
            size = header.sectionSize(index)
            if size > 0:
                widths[key] = size
        settings.person_list_column_widths = widths

    def _restore_column_widths(self) -> None:
        """Apply the saved column widths, ignoring unknown or unusable values."""
        settings = self._app.app_settings_service._settings
        saved = getattr(settings, "person_list_column_widths", {}) or {}
        header = self._tree_widget.header()
        for index, key in enumerate(PERSON_LIST_COLUMN_KEYS):
            width = saved.get(key)
            if isinstance(width, int) and _MIN_COLUMN_WIDTH <= width <= _MAX_COLUMN_WIDTH:
                header.resizeSection(index, width)

    def _restore_column_visibility(self) -> None:
        """Restore column visibility from persisted application settings.

        Called during startup to apply saved visibility state. Falls back
        to all-visible defaults if settings cannot be read.
        """
        settings = self._app.app_settings_service._settings
        visibility = settings.column_visibility

        self._tree_widget.setColumnHidden(1, not getattr(visibility, 'birth_date', True))
        self._tree_widget.setColumnHidden(2, not getattr(visibility, 'birth_place', True))
        self._tree_widget.setColumnHidden(3, not getattr(visibility, 'death_date', True))
        self._tree_widget.setColumnHidden(4, not getattr(visibility, 'death_place', True))
        self._tree_widget.setColumnHidden(5, not visibility.titel)
        self._tree_widget.setColumnHidden(6, not visibility.yrke)
        self._tree_widget.setColumnHidden(7, not visibility.kluster)
        self._tree_widget.setColumnHidden(8, not visibility.dna_company)
        self._tree_widget.setColumnHidden(9, not getattr(visibility, 'boende', False))
        self._tree_widget.setColumnHidden(10, not getattr(visibility, 'research', True))

    def _connect_signals(self) -> None:
        """Connect button signals and tree selection signals."""
        self._toggle_button.toggled.connect(self._on_toggle_changed)
        self._filter_button.clicked.connect(self._on_filter_button_clicked)

        self._tree_widget.currentItemChanged.connect(self._on_item_clicked)
        self._tree_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        self._tree_widget.person_context_requested.connect(
            self._on_context_menu_requested
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def _compute_lineage_sets(self) -> None:
        """Recompute ancestor/descendant sets from main_person_id.

        Caches the results on the panel instance. Returns early if the
        main_person_id has not changed since the last computation. Clears
        both sets when main_person_id is None or empty.
        """
        data = self._app.project_service.data
        main_person_id = (
            data.project.main_person_id
            if hasattr(data, "project") and data.project is not None
            else None
        )

        # No main person → no dots
        if not main_person_id:
            self._ancestor_ids = set()
            self._descendant_ids = set()
            self._lineage_main_person_id = None
            return

        # Same main person → use cached sets
        if main_person_id == self._lineage_main_person_id:
            return

        # Recompute
        computer = LineageComputer(data)
        self._ancestor_ids = computer.get_ancestors(main_person_id)
        self._descendant_ids = computer.get_descendants(main_person_id)
        self._lineage_main_person_id = main_person_id

    def refresh(self) -> None:
        """Refresh the person list from the current project data.

        Call this when the project data changes (e.g., after import, edit).
        """
        self._refreshing = True
        try:
            data = self._app.project_service.data
            families = data.families if hasattr(data, "families") else []
            dna_clusters = data.dna_clusters if hasattr(data, "dna_clusters") else []
            dna_profiles = data.dna_profiles if hasattr(data, "dna_profiles") else []
            dna_companies = data.dna_companies if hasattr(data, "dna_companies") else []
            self._compute_lineage_sets()
            self._connect_merge_sources()
            # One CandidateIndex per refresh; rows only do dictionary lookups.
            self._candidate_index = self._build_candidate_index(data)
            self._summary_index = None
            self._display_list = build_person_display_list(
                data.persons,
                data.events,
                data.places,
                families,
                dna_clusters,
                dna_profiles=dna_profiles,
                dna_companies=dna_companies,
                ancestor_ids=self._ancestor_ids,
                descendant_ids=self._descendant_ids,
                residences=data.residences if hasattr(data, "residences") else [],
                research_index=self._build_research_index(),
                candidate_index=self._candidate_index,
            )
            self._apply_current_view()
        finally:
            self._refreshing = False

    def apply_filter_model(self, model: FilterModel) -> None:
        """Apply the filter model from the FilterDialog (Applied_State).

        Automatically switches to filtered view so the user immediately
        sees the filter results. The evaluator runs exactly once.

        Args:
            model: The applied filter model.
        """
        self._applied_filter_model = model
        self._update_filter_button_text()
        if self._filter_dialog is not None:
            self._filter_dialog.set_applied_model(model.clone())
            self._feed_dialog_project_data()
        if not self._showing_filtered:
            # Toggling evaluates and rebuilds the list.
            self._toggle_button.setChecked(True)
        else:
            self._refreshing = True
            try:
                self._apply_current_view()
            finally:
                self._refreshing = False

    def _recompute_filtered_ids(self) -> set[str]:
        """Evaluate the applied filter model against the live project data."""
        data = self._app.project_service.data
        if data is None:
            return set()
        return FilterEvaluator.evaluate(data, self._applied_filter_model)

    def reset_filter_model(self) -> None:
        """Forget the applied filter (project opened, created, loaded or closed).

        Resets the applied model, the button text and the dialog's applied and
        edited state to the Neutral_State, and returns to the all-persons view
        (which also drops any person-id filter and refreshes the counter).
        """
        self._applied_filter_model = FilterModel()
        self._update_filter_button_text()
        if self._filter_dialog is not None:
            self._filter_dialog.set_applied_model(FilterModel())
        self._refreshing = True
        try:
            if self._toggle_button.isChecked():
                # Leaving the filtered view rebuilds the list and the counter.
                self._toggle_button.setChecked(False)
            else:
                self._apply_current_view()
        finally:
            self._refreshing = False

    def _update_filter_button_text(self) -> None:
        """Show a check mark on the filter button while a filter is active."""
        active = self._applied_filter_model.total_count() > 0
        self._filter_button.setText("Filter... ✓" if active else "Filter...")

    def select_person_in_list(self, person_id: str) -> None:
        """Make a person in the shown list the current item (emits person_selected)."""
        for i in range(self._tree_widget.topLevelItemCount()):
            item = self._tree_widget.topLevelItem(i)
            if item and item.data(0, Qt.ItemDataRole.UserRole) == person_id:
                self._tree_widget.setCurrentItem(item)
                self._tree_widget.scrollToItem(item)
                break
    def select_person_from_diagram(self, person_id: str) -> None:
        """Select and scroll to a person without emitting person_selected signal.

        Called when the diagram panel activates a person (e.g. via A-key shortcut).
        Uses a guard flag to prevent circular signal loops.

        Args:
            person_id: The ID of the person to select.
        """
        # Check if person_id exists in the full (unfiltered) list
        person_in_full_list = any(
            p.person_id == person_id for p in self._display_list
        )
        if not person_in_full_list:
            # Person not found at all — clear selection, don't change view
            self._tree_widget.setCurrentItem(None)
            return

        self._syncing_from_diagram = True
        try:
            # If currently showing filtered view and person not in filtered list,
            # switch to unfiltered view
            if self._showing_filtered:
                person_in_filtered = any(
                    p.person_id == person_id for p in self._filtered_list
                )
                if not person_in_filtered:
                    # Switch to unfiltered: setChecked(False) triggers
                    # _on_toggle_changed which updates text and rebuilds list
                    self._toggle_button.setChecked(False)

            # Find and select the item in the tree widget
            for i in range(self._tree_widget.topLevelItemCount()):
                item = self._tree_widget.topLevelItem(i)
                if item and item.data(0, Qt.ItemDataRole.UserRole) == person_id:
                    self._tree_widget.setCurrentItem(item)
                    self._tree_widget.scrollToItem(item)
                    break
        finally:
            self._syncing_from_diagram = False

    def get_selected_person_id(self) -> Optional[str]:
        """Return the person ID of the currently selected item, or None."""
        current = self._tree_widget.currentItem()
        if current is not None:
            return current.data(0, Qt.ItemDataRole.UserRole)
        return None

    def apply_person_list_config(self, config) -> None:
        """Apply person list configuration to show/hide columns and icons.

        Args:
            config: PersonListConfig with visibility flags.
        """
        from slaktbusken.persistence.settings_io import PersonListConfig

        if not isinstance(config, PersonListConfig):
            return

        self._person_list_config = config

        # Column mapping: header index → config field
        # Columns: 0=Namn, 1=Födelsedatum, 2=Födelseort, 3=Dödsdatum, 4=Dödsort,
        #          5=Titel, 6=Yrke, 7=Kluster, 8=DNA
        header = self._tree_widget.header()
        header.setSectionHidden(1, not config.birth_date)
        header.setSectionHidden(2, not config.birth_place)
        header.setSectionHidden(3, not config.death_date)
        header.setSectionHidden(4, not config.death_place)
        header.setSectionHidden(5, not config.title)
        header.setSectionHidden(6, not config.occupation)
        header.setSectionHidden(7, not config.clusters)
        header.setSectionHidden(8, not config.dna)
        header.setSectionHidden(10, not config.research)

        # Refresh the list to apply icon/date visibility changes
        self._apply_current_view()

    # ------------------------------------------------------------------
    # Private slots
    # ------------------------------------------------------------------

    def _on_toggle_changed(self, checked: bool) -> None:
        """Handle toggle button state change.

        Args:
            checked: True when showing filtered, False when showing all.
        """
        self._showing_filtered = checked
        if checked:
            self._toggle_button.setText("Visa alla")
        else:
            self._toggle_button.setText("Visa filtrerade")
        self._refreshing = True
        try:
            self._apply_current_view()
        finally:
            self._refreshing = False

    def _on_filter_button_clicked(self) -> None:
        """Open the FilterDialog (non-modal)."""
        from slaktbusken.ui.dialogs.filter_dialog.filter_dialog import FilterDialog

        if self._filter_dialog is None:
            # The splitter state lives in the app settings and is written to
            # disk when the program closes, like the comparison window's.
            self._filter_dialog = FilterDialog(
                self,
                state_store=lambda: self._app.app_settings_service._settings.filter_dialog_state,
            )
            self._filter_dialog.filter_applied.connect(self.apply_filter_model)
        # Start from the Applied_State (a clone, so the dialog's Edited_State
        # never aliases the panel's model).
        if not self._filter_dialog.isVisible():
            self._filter_dialog.set_applied_model(self._applied_filter_model.clone())
        self._feed_dialog_project_data()
        self._filter_dialog.show()
        self._filter_dialog.raise_()
        self._filter_dialog.activateWindow()

    def _feed_dialog_project_data(self) -> None:
        """Pass the live project data to the filter dialog."""
        if self._filter_dialog is not None:
            self._filter_dialog.set_project_data(self._app.project_service.data)

    def _apply_current_view(self) -> None:
        """Update the list widget based on the current toggle state."""
        if self._showing_filtered:
            matching_ids = self._recompute_filtered_ids()
            self._filtered_list = [
                p for p in self._display_list if p.person_id in matching_ids
            ]
            self._update_list_widget()
        else:
            self._filtered_list = list(self._display_list)
            self._update_list_widget()
        self._emit_person_count()

    def _emit_person_count(self) -> None:
        """Emit the person_count_changed signal with current counts."""
        total = len(self._display_list)
        if self._showing_filtered:
            filtered = len(self._filtered_list)
            self.person_count_changed.emit(total, filtered)
        else:
            self.person_count_changed.emit(total, None)

    # ------------------------------------------------------------------
    # Research and candidate indicators
    # ------------------------------------------------------------------

    def _research_setting_enabled(self) -> bool:
        """Return the combined "Forskningsuppslag och dubletter" setting."""
        cfg = self._person_list_config
        return bool(cfg.research) if cfg is not None else True

    @staticmethod
    def _build_candidate_index(data) -> CandidateIndex | None:
        try:
            return CandidateIndex.build(data)
        except Exception:  # noqa: BLE001 - the list must still show without candidates
            logger.exception("Kunde inte bygga kandidatindex för personlistan.")
            return None

    def _candidate_tooltip(self, person_id: str) -> str:
        """Tooltip text of the candidate indicator; built only on hover."""
        if self._candidate_index is None:
            return ""
        if self._summary_index is None:
            self._summary_index = PersonSummaryIndex.build(self._app.project_service.data)
        return "\n".join(
            self._candidate_index.tooltip_lines(person_id, self._summary_index)
        )

    def _on_research_indicator_clicked(self, person_id: str) -> None:
        """Open the research overview filtered to this person."""
        from slaktbusken.ui.research_gateway import get_research_gateway

        gateway = get_research_gateway()
        if gateway is not None:
            gateway.show_research_for_entity("person", person_id, person_filter=person_id)

    def _on_candidate_indicator_clicked(self, person_id: str, kind: str) -> None:
        """Open the candidate register or the merge history for this person."""
        from slaktbusken.ui.merge.merge_gateway import get_merge_gateway

        gateway = get_merge_gateway()
        if gateway is None:
            return
        if kind == "history":
            gateway.open_history(person_id)
        else:
            gateway.open_register(person_id)

    def _connect_merge_sources(self) -> None:
        """Listen for merge changes from the project service and the gateway."""
        if self._merge_remove is None:
            try:
                add = self._app.project_service.add_merge_listener
                remove = add(self._on_merge_changed)
                self._merge_remove = remove
                if callable(remove):
                    self.destroyed.connect(lambda *_: remove())
            except Exception:  # noqa: BLE001 - no project service (e.g. in tests)
                self._merge_remove = None
        from slaktbusken.ui.merge.merge_gateway import get_merge_gateway

        gateway = get_merge_gateway()
        if gateway is not None and gateway is not self._merge_gateway_connected:
            try:
                gateway.merge_changed.connect(self._on_merge_changed)
                self._merge_gateway_connected = gateway
            except Exception:  # noqa: BLE001
                logger.exception("Kunde inte ansluta till sammanslagningsgatewayen.")

    def _on_merge_changed(self, *_args) -> None:
        """Refresh the candidate indicators of changed rows in place.

        Neither the project nor the list is reloaded, so scroll position and
        selection stay as they are.
        """
        try:
            data = self._app.project_service.data
        except Exception:  # noqa: BLE001
            return
        index = self._build_candidate_index(data)
        self._candidate_index = index
        self._summary_index = None
        by_id = {p.person_id: p for p in self._display_list}
        for info in by_id.values():
            self._apply_candidate_state(info, index)
        tree = self._tree_widget
        for row in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(row)
            info = by_id.get(item.data(0, Qt.ItemDataRole.UserRole))
            if info is None:
                continue
            colour = info.candidate_colour if info.candidate_colour != CANDIDATE_NONE else None
            if (
                item.data(_RESEARCH_COLUMN, _ROLE_CANDIDATE_COLOUR) != colour
                or item.data(_RESEARCH_COLUMN, _ROLE_CANDIDATE_KIND)
                != (info.candidate_kind if colour else None)
            ):
                item.setData(_RESEARCH_COLUMN, _ROLE_CANDIDATE_COLOUR, colour)
                item.setData(
                    _RESEARCH_COLUMN,
                    _ROLE_CANDIDATE_KIND,
                    info.candidate_kind if colour else None,
                )
        tree.viewport().update()

    @staticmethod
    def _apply_candidate_state(
        info: PersonDisplayInfo, index: CandidateIndex | None
    ) -> None:
        if index is None:
            info.candidate_colour, info.candidate_kind = CANDIDATE_NONE, ""
        else:
            info.candidate_colour = index.colour(info.person_id)
            info.candidate_kind = candidate_kind(index, info.person_id)

    def _build_research_index(self) -> ResearchIndex | None:
        """Build research lookups from the open project, or None without one."""
        try:
            return ResearchIndex(self._app.project_service.data)
        except Exception:  # noqa: BLE001 - the list must still show without research
            logger.exception("Kunde inte bygga forskningsindex för personlistan.")
            return None

    def _on_header_clicked(self, section: int) -> None:
        """Cycle the research column sort: most open first, fewest first, default."""
        if section != _RESEARCH_COLUMN:
            return
        order = {None: "desc", "desc": "asc", "asc": None}
        self._research_sort = order[self._research_sort]
        header = self._tree_widget.header()
        if self._research_sort is None:
            header.setSortIndicatorShown(False)
        else:
            header.setSortIndicatorShown(True)
            header.setSortIndicator(
                _RESEARCH_COLUMN,
                Qt.SortOrder.DescendingOrder
                if self._research_sort == "desc"
                else Qt.SortOrder.AscendingOrder,
            )
        self._update_list_widget()

    def _sorted_for_display(self) -> list[PersonDisplayInfo]:
        """Return the filtered list, ordered by research counts when that sort is on.

        The sort is stable, so persons with equal counts keep their
        alphabetical order.
        """
        if self._research_sort is None:
            return self._filtered_list
        return sorted(
            self._filtered_list,
            key=lambda p: research_sort_key(p.research_counts),
            reverse=self._research_sort == "desc",
        )

    def _get_all_persons_names(self) -> dict[str, list[Name]]:
        """Build a mapping of person_id to all their Name records.

        Used for multi-name filtering.
        """
        data = self._app.project_service.data
        return {person.id: person.names for person in data.persons}

    def _update_list_widget(self) -> None:
        """Rebuild the QTreeWidget items from the filtered list.

        Uses QTreeWidgetItem for each person with text columns for Namn,
        Födelsedatum, Födelseort, Dödsdatum, Dödsort, Titel, Yrke, Kluster,
        and DNA company names. The first column includes gender icon, dot
        indicators, and multiple-names marker.
        """
        self._tree_widget.clear()

        if not self._filtered_list:
            self._no_results_label.setVisible(True)
            self._tree_widget.setVisible(False)
            return

        self._no_results_label.setVisible(False)
        self._tree_widget.setVisible(True)

        # Pre-build company name lookup for DNA column
        data = self._app.project_service.data
        main_person_id = (
            data.project.main_person_id
            if hasattr(data, "project") and data.project is not None
            else None
        )
        company_name_by_id: dict[str, str] = {
            c.id: c.name for c in data.dna_companies
        }
        # Store lookups for the DNA icon delegate
        self._company_by_id = {c.id: c for c in data.dna_companies}
        self._media_by_id = {m.id: m for m in data.media}

        research_enabled = self._research_setting_enabled()
        self._research_delegate.set_enabled(research_enabled)

        # Suspend UI updates while populating
        self._tree_widget.setUpdatesEnabled(False)
        try:
            items: list[QTreeWidgetItem] = []
            for person_info in self._sorted_for_display():
                # Build name display text
                name_text = self._format_person_display(person_info)

                display_name = name_text

                # DNA company names (for tooltip only; icons drawn by delegate)
                dna_text = ""
                if person_info.dna_company_ids:
                    dna_names = [
                        company_name_by_id.get(cid, "?")
                        for cid in person_info.dna_company_ids[:5]
                    ]
                    dna_text = ", ".join(dna_names)

                # Create tree item with columns (column 8 text empty; delegate paints icons)
                tree_item = QTreeWidgetItem([
                    display_name,
                    person_info.birth_date,
                    person_info.birth_place,
                    person_info.death_date,
                    person_info.death_place,
                    person_info.title,
                    person_info.occupation,
                    person_info.cluster_names_display,
                    "",
                    person_info.residence_intervals,
                    format_research_counts(person_info.research_counts),
                ])

                # Store person_id in UserRole on column 0
                tree_item.setData(0, Qt.ItemDataRole.UserRole, person_info.person_id)

                # Store DNA company IDs for the icon delegate
                if person_info.dna_company_ids:
                    tree_item.setData(8, _ROLE_DNA_COMPANY_IDS, person_info.dna_company_ids[:5])

                # Store lineage flags for the dot delegate
                if person_info.is_ancestor:
                    tree_item.setData(0, _ROLE_IS_ANCESTOR, True)
                if person_info.is_descendant:
                    tree_item.setData(0, _ROLE_IS_DESCENDANT, True)
                if person_info.name_count > 1:
                    tree_item.setData(0, _ROLE_HAS_MULTI_NAMES, True)
                if person_info.person_id == main_person_id:
                    tree_item.setData(0, _ROLE_IS_MAIN_PERSON, True)

                # Set gender icon (respects config)
                cfg = self._person_list_config
                show_sex = cfg.sex if cfg else True
                show_relation = cfg.relation if cfg else True
                show_multi_names = cfg.multiple_names if cfg else True

                if show_sex:
                    pixmap = icon_registry.get_gender_icon(person_info.sex)
                    tree_item.setIcon(0, QIcon(pixmap))

                # Only store relation/multi-names data if config enables them
                if not show_relation:
                    tree_item.setData(0, _ROLE_IS_ANCESTOR, False)
                    tree_item.setData(0, _ROLE_IS_DESCENDANT, False)
                    tree_item.setData(0, _ROLE_IS_MAIN_PERSON, False)
                if not show_multi_names:
                    tree_item.setData(0, _ROLE_HAS_MULTI_NAMES, False)

                # Tooltips
                tooltip_parts: list[str] = []
                if person_info.is_ancestor and person_info.is_descendant:
                    tooltip_parts.append("Anfader & ättling")
                elif person_info.is_ancestor:
                    tooltip_parts.append("Anfader")
                elif person_info.is_descendant:
                    tooltip_parts.append("Ättling")
                if person_info.name_count > 1:
                    tooltip_parts.append(self._format_names_tooltip(person_info.all_names))
                if person_info.title:
                    tree_item.setToolTip(5, person_info.title)
                if person_info.occupation:
                    tree_item.setToolTip(6, person_info.occupation)
                if person_info.cluster_names_display:
                    tree_item.setToolTip(7, person_info.cluster_names_display)
                if dna_text:
                    tree_item.setToolTip(8, dna_text)
                if person_info.residence_intervals:
                    tree_item.setToolTip(9, person_info.residence_intervals)
                state = indicator_state(person_info.research_counts)
                color = indicator_color(state)
                # The delegate draws glyph, text and candidate indicator from these roles.
                tree_item.setData(_RESEARCH_COLUMN, _ROLE_CELL_PERSON_ID, person_info.person_id)
                if color is not None:
                    tree_item.setForeground(_RESEARCH_COLUMN, QBrush(QColor(color)))
                    tree_item.setData(_RESEARCH_COLUMN, _ROLE_RESEARCH_COLOR, color)
                    tree_item.setData(
                        _RESEARCH_COLUMN,
                        _ROLE_RESEARCH_TOOLTIP,
                        indicator_tooltip(person_info.research_counts),
                    )
                if person_info.candidate_colour != CANDIDATE_NONE:
                    tree_item.setData(
                        _RESEARCH_COLUMN, _ROLE_CANDIDATE_COLOUR, person_info.candidate_colour
                    )
                    tree_item.setData(
                        _RESEARCH_COLUMN, _ROLE_CANDIDATE_KIND, person_info.candidate_kind
                    )
                if not research_enabled:
                    tree_item.setText(_RESEARCH_COLUMN, "")
                if tooltip_parts:
                    tree_item.setToolTip(0, "\n".join(tooltip_parts))

                items.append(tree_item)

            self._tree_widget.addTopLevelItems(items)
        finally:
            self._tree_widget.setUpdatesEnabled(True)

    def _build_dot_html(self, info: PersonDisplayInfo) -> str:
        """Build HTML text for the ancestry/descendancy dot indicator.

        Args:
            info: The person display info.

        Returns:
            HTML string with colored dots, or empty string if neither flag is set.
        """
        parts: list[str] = []
        if info.is_ancestor:
            parts.append('<span style="color:#C0392B;">●</span>')
        if info.is_descendant:
            parts.append('<span style="color:#27AE60;">●</span>')
        return "".join(parts)

    def _resolve_dna_icon_cached(
        self,
        company_id: str,
        company_by_id: dict[str, DnaCompany],
        media_by_id: dict[str, "MediaItem"],
    ) -> QPixmap:
        """Resolve DNA company icon using pre-built lookups, with caching.

        Uses an instance-level cache (_dna_icon_cache) to avoid repeated disk
        reads for the same company icon.

        Args:
            company_id: The ID of the DNA company.
            company_by_id: Pre-built company lookup dict.
            media_by_id: Pre-built media lookup dict.

        Returns:
            A 16×16 QPixmap with the company logo or a gray placeholder.
        """
        # Check cache first
        if not hasattr(self, "_dna_icon_cache"):
            self._dna_icon_cache: dict[str, QPixmap] = {}
        if company_id in self._dna_icon_cache:
            return self._dna_icon_cache[company_id]

        company = company_by_id.get(company_id)
        if company is None or not company.logo_media_id:
            pixmap = self._placeholder_icon()
            self._dna_icon_cache[company_id] = pixmap
            return pixmap

        media_item = media_by_id.get(company.logo_media_id)
        if media_item is None or not media_item.file:
            pixmap = self._placeholder_icon()
            self._dna_icon_cache[company_id] = pixmap
            return pixmap

        project_path = self._app.project_service.project_path
        if project_path is not None:
            import unicodedata
            normalized_file = unicodedata.normalize("NFC", media_item.file)
            icon_path = project_path.parent / normalized_file
            if icon_path.exists():
                loaded = QPixmap(str(icon_path))
                if not loaded.isNull():
                    pixmap = loaded.scaled(
                        16, 16,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    self._dna_icon_cache[company_id] = pixmap
                    return pixmap
                else:
                    logger.warning("Failed to load DNA icon: %s", icon_path)
            else:
                logger.warning("DNA icon file not found: %s", icon_path)

        pixmap = self._placeholder_icon()
        self._dna_icon_cache[company_id] = pixmap
        return pixmap

    def _resolve_dna_icon(self, company_id: str) -> QPixmap:
        """Resolve DNA company icon from media or return a placeholder.

        Legacy method kept for backward compatibility. Prefer
        _resolve_dna_icon_cached for bulk operations.

        Args:
            company_id: The ID of the DNA company.

        Returns:
            A 16×16 QPixmap with the company logo or a gray placeholder.
        """
        data = self._app.project_service.data
        company_by_id = {c.id: c for c in data.dna_companies}
        media_by_id = {m.id: m for m in data.media}
        return self._resolve_dna_icon_cached(company_id, company_by_id, media_by_id)

    def _placeholder_icon(self) -> QPixmap:
        """Return a cached 16×16 gray placeholder icon.

        Returns:
            A 16×16 QPixmap filled with light gray.
        """
        if not hasattr(self, "_placeholder_pixmap"):
            from PySide6.QtGui import QColor
            pixmap = QPixmap(16, 16)
            pixmap.fill(QColor(200, 200, 200))
            self._placeholder_pixmap = pixmap
        return self._placeholder_pixmap

    def _get_company_name(self, company_id: str) -> str:
        """Look up the display name of a DNA company by ID.

        Args:
            company_id: The company ID to look up.

        Returns:
            The company name, or empty string if not found.
        """
        data = self._app.project_service.data
        for c in data.dna_companies:
            if c.id == company_id:
                return c.name
        return ""

    def _format_names_tooltip(self, all_names: list[tuple[str, str, str]]) -> str:
        """Format the multiple-names tooltip text.

        Each name record is shown on one line as "type: given surname",
        omitting empty components.

        Args:
            all_names: List of (type, given, surname) tuples.

        Returns:
            Multi-line tooltip text.
        """
        return format_names_tooltip(all_names)

    def _format_person_display(self, info: PersonDisplayInfo) -> str:
        """Format a person's display text for the list.

        Shows: "Surname, Given (birth–death)" with years where available.
        Years always appear in the name column regardless of config.
        No death recorded = no "?" shown. Death without year = "?".

        Args:
            info: The person display info.

        Returns:
            Formatted display string.
        """
        name_part = f"{info.surname}, {info.given}"

        if info.birth_year or info.death_year:
            birth_display = info.birth_year if info.birth_year else "?"
            death_display = info.death_year
            if death_display:
                return f"{name_part} ({birth_display}\u2013{death_display})"
            else:
                return f"{name_part} ({birth_display}\u2013)"

        return name_part

    def _format_person_html(self, info: PersonDisplayInfo) -> str:
        """Format a person's display text as HTML with tilltalsnamn underlined.

        Shows: "Surname, Given1 <u>Given2</u> Given3 (birth–death)" where the
        tilltalsnamn part is wrapped in <u> tags. If no tilltalsnamn is marked,
        all given names are rendered without underline.

        The raw asterisk is never displayed.

        Args:
            info: The person display info.

        Returns:
            HTML string for rendering in a QLabel.
        """
        # Build the given name portion with underline on tilltalsnamn
        given_parts = info.given.split() if info.given else []
        if info.tilltalsnamn_index is not None and 0 <= info.tilltalsnamn_index < len(given_parts):
            html_given_parts: list[str] = []
            for i, part in enumerate(given_parts):
                if i == info.tilltalsnamn_index:
                    html_given_parts.append(f"<u>{part}</u>")
                else:
                    html_given_parts.append(part)
            given_html = " ".join(html_given_parts)
        else:
            given_html = info.given

        name_html = f"{info.surname}, {given_html}"

        # Add years if available
        if info.birth_year or info.death_year:
            birth = info.birth_year if info.birth_year else "?"
            death = info.death_year
            if death:
                return f"{name_html} ({birth}\u2013{death})"
            else:
                return f"{name_html} ({birth}\u2013)"
        return name_html

    def _on_item_clicked(self, current: QTreeWidgetItem, previous: QTreeWidgetItem) -> None:
        """Handle single-click: emit person_selected signal.

        Args:
            current: The newly selected item.
            previous: The previously selected item.
        """
        if self._syncing_from_diagram or self._refreshing:
            return
        if current is not None:
            person_id = current.data(0, Qt.ItemDataRole.UserRole)
            if person_id:
                self.person_selected.emit(person_id)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        """Handle double-click: emit person_edit_requested signal.

        Args:
            item: The double-clicked item.
            column: The column that was double-clicked.
        """
        if item is not None:
            person_id = item.data(0, Qt.ItemDataRole.UserRole)
            if person_id:
                self.person_edit_requested.emit(person_id)

    def selected_ids_in_list_order(self) -> list[str]:
        """Ids of the selected rows, ordered as the rows appear in the list."""
        from slaktbusken.services.comparison_session import order_by_person_list

        tree = self._tree_widget
        list_order = [
            tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
            for i in range(tree.topLevelItemCount())
        ]
        selected = [
            it.data(0, Qt.ItemDataRole.UserRole) for it in tree.selectedItems()
        ]
        return order_by_person_list([s for s in selected if s], list_order)

    def _show_empty_space_menu(self, pos) -> None:
        """Right-click on empty space: the merge entries, both disabled."""
        from slaktbusken.ui.context_menu_builder import (
            COMPARE_ACTION,
            MARK_CANDIDATES_ACTION,
        )

        menu = QMenu(self)
        compare = menu.addAction("Jämför personer...")
        compare.setData((COMPARE_ACTION, ()))
        compare.setEnabled(False)
        mark = menu.addAction("Markera som sammanslagningskandidater")
        mark.setData((MARK_CANDIDATES_ACTION, ()))
        mark.setEnabled(False)
        self._exec_menu(menu, self._tree_widget.mapToGlobal(pos))

    def _person_has_history(self, person_id: str) -> bool:
        """True when the candidate index records merge history for the person."""
        index = self._candidate_index
        if index is None:
            return False
        try:
            return bool(index.relations(person_id).has_history)
        except Exception:  # noqa: BLE001 - the menu must still open
            return False

    def _exec_menu(self, menu: QMenu, global_pos: QPoint):
        """Show the context menu modally and return the chosen action.

        A single place for the blocking call, so widget tests can replace it.
        """
        return menu.exec(global_pos)

    def _on_context_menu_requested(self, pos, keyboard: bool = False) -> None:
        """Handle the context menu of the person list.

        The selection is never changed here (the press handling has already
        applied ``rows_after_right_click``). Uses ContextMenuBuilder to create
        and show the standard person context menu, then emits
        context_menu_action with the selected action.

        Args:
            pos: The local position of the right-click within the list widget.
            keyboard: True when the menu was invoked from the keyboard; the
                current selection is then used as is.
        """
        from slaktbusken.ui.context_menu_builder import (
            COMPARE_ACTION,
            SHOW_HISTORY_ACTION,
            ContextMenuBuilder,
            merge_action_ids,
        )

        if keyboard:
            item = self._tree_widget.currentItem()
            if item is None:
                self._show_empty_space_menu(pos)
                return
        else:
            item = self._tree_widget.itemAt(pos)
            if item is None:
                self._show_empty_space_menu(pos)
                return

        person_id = item.data(0, Qt.ItemDataRole.UserRole)
        if not person_id:
            return

        selected_ids = self.selected_ids_in_list_order()
        if not keyboard and person_id not in selected_ids:
            selected_ids = [person_id]

        # Determine main person id
        main_person_id: Optional[str] = None
        data = self._app.project_service.data
        if data is not None and hasattr(data, "project"):
            main_person_id = data.project.main_person_id

        builder = ContextMenuBuilder()
        menu = builder.build_person_menu(
            person_id,
            main_person_id,
            self,
            selected_ids=selected_ids,
            project_open=self._app.project_service.project_path is not None,
            has_history=self._person_has_history(person_id),
        )

        action = self._exec_menu(menu, self._tree_widget.mapToGlobal(pos))
        if action is None:
            return

        action_data = action.data()
        if (
            isinstance(action_data, tuple)
            and len(action_data) == 2
            and action_data[0] == SHOW_HISTORY_ACTION
        ):
            from slaktbusken.ui.merge.merge_gateway import get_merge_gateway

            gateway = get_merge_gateway()
            if gateway is not None:
                gateway.open_history(action_data[1])
            return

        merge_action = merge_action_ids(action)
        if merge_action is not None:
            kind, ids = merge_action
            if kind == COMPARE_ACTION:
                self.compare_requested.emit(ids)
            else:
                self.mark_candidates_requested.emit(ids)
            return

        action_data = action.data()
        if action_data and isinstance(action_data, tuple) and len(action_data) == 2:
            action_type, pid = action_data
            if action_type == "show_relationship" and pid == main_person_id:
                return
            self.context_menu_action.emit(action_type, pid)
