"""Event editor widget.

Provides a form-based editor for Event records: type selection,
participants management, date/place, source references, and media links.
Validates that type and at least one participant are set before save.
All UI text is in Swedish.
"""

from __future__ import annotations

from slaktbusken.services.editor_registry import EditorRegistry
from slaktbusken.ui.editors.registry_participation import EditorRegistryParticipant

import logging
import uuid
from html import escape as _escape
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from slaktbusken.services.photo_service import PhotoService

from slaktbusken.model.date_semantics import (
    display_year,
    effective_qualifier,
    format_date_sv,
)
from slaktbusken.model.event import (
    DateValue,
    Event,
    Participant,
    SourceRef,
)
from slaktbusken.model.event_citations import (
    CitationContext,
    context_label_sv,
    event_citations,
)
from slaktbusken.model.media import LinkedEntity, MediaItem
from slaktbusken.model.person import Person
from slaktbusken.model.project import ProjectData
from slaktbusken.model.source import Source
from slaktbusken.services.event_media_service import EventMediaService
from slaktbusken.services.source_lookup import (
    find_identical_source,
    find_source_for_reference,
)
from slaktbusken.ui.editors.source_reference_offer import offer_missing_references
from slaktbusken.services.source_aspects import (
    ASPECT_LABELS,
    get_aspects_for_event_type,
)
from slaktbusken.ui.editors.event_assembler import (
    CHOICE_LABELS_SV,
    DEFAULT_CHOICE,
    CitationChoice,
    CitationRow,
    DateFormState,
    EventFormState,
    PromptNeed,
    assemble_event,
    prompts_needed,
    prompt_text_sv,
    validate_date_form,
)
from slaktbusken.ui.generated.ui_event_editor import Ui_EventEditor
from slaktbusken.ui.research_gateway import ResearchSection
from slaktbusken.ui.widgets.search_combo_box import SearchComboBox, sort_by_display_text
from slaktbusken.services.safe_io import is_safe_media_extension, resolve_within
from slaktbusken.ui.swedish_locale import (
    SOURCE_QUALITY_LABELS,
    get_event_type_label,
    order_event_types,
)

logger = logging.getLogger(__name__)

# Qualifier choices of the date section: (Swedish label, qualifier key).
DATE_QUALIFIER_CHOICES: list[tuple[str, str]] = [
    ("Exakt", "exact"),
    ("Ungefär", "about"),
    ("Uppskattat", "estimated"),
    ("Beräknat", "calculated"),
    ("Före", "before"),
    ("Efter", "after"),
    ("Mellan", "between"),
    ("Från\u2013till", "from_to"),
    ("Från", "from"),
    ("Till", "to"),
]
_RANGE_QUALIFIER_KEYS = ("between", "from_to")

DATE_CALENDAR_CHOICES: list[tuple[str, str]] = [
    ("Gregorianskt", "gregorian"),
    ("Julianskt", "julian"),
]

UNPARSED_DATE_TITLE_SV = "Tolkades inte vid import"
UNPARSED_DATE_EXPLANATION_SV = (
    'Det ursprungliga datumet i GEDCOM-filen kunde inte tolkas och sparas som '
    'text: "{text}". Det bevaras oförändrat tills du anger ett nytt datum.'
)

# Citation contexts offered in the "Gäller" column, in display order.
_CONTEXT_ORDER = (
    CitationContext.EVENT,
    CitationContext.DATE,
    CitationContext.PLACE,
    CitationContext.FROM_PLACE,
)
_NOTE_COLUMN = 2
_CONTEXT_COLUMN = 3

# Sources visible at once in the "Källhänvisningar" table without scrolling.
_SOURCE_VISIBLE_ROWS = 3

# Individual event types
INDIVIDUAL_EVENT_TYPES: list[str] = [
    "adoption",
    "adoption_ended",
    "foster_home",
    "foster_home_ended",
    "baptism",
    "birth",
    "blessing",
    "burial",
    "census",
    "confirmation",
    "cremation",
    "death",
    "emigration",
    "first_communion",
    "flytt",
    "gender_correction",
    "graduation",
    "immigration",
    "name_change",
    "retirement",
    "will",
    "custom_individual_event",
]

# Family event types
FAMILY_EVENT_TYPES: list[str] = [
    "divorce",
    "divorce_filed",
    "engagement",
    "marriage",
    "custom_family_event",
]

# All event types combined
ALL_EVENT_TYPES: list[str] = INDIVIDUAL_EVENT_TYPES + FAMILY_EVENT_TYPES

# Custom event type identifiers (require custom_type_name)
CUSTOM_EVENT_TYPES: set[str] = {"custom_individual_event", "custom_family_event"}

# Event types that support the event-media section
EVENT_MEDIA_TYPES: set[str] = {"death", "funeral"}

# Non-photo media types available in the "Annan media" section.
# Label (Swedish) → stored type key.
NON_PHOTO_MEDIA_TYPES: list[tuple[str, str]] = [
    ("Film", "film"),
    ("Ljud", "ljud"),
    ("Inbjudan", "inbjudan"),
    ("Dödsannons", "dödsannons"),
    ("Tackannons", "tackannons"),
    ("Minnesruna", "minnesruna"),
    ("Program", "program"),
    ("Brev", "brev"),
    ("Tidningsklipp", "tidningsklipp"),
    ("Vigselbevis", "vigselbevis"),
    ("Dopbevis", "dopbevis"),
    ("Konfirmationsbevis", "konfirmationsbevis"),
    ("Testamente", "testamente"),
    ("Bouppteckning", "bouppteckning"),
    ("Betyg / Intyg", "betyg"),
    ("Flyttbetyg", "flyttbetyg"),
    ("Pass", "pass"),
    ("Militärpass", "militärpass"),
    ("Karta", "karta"),
    ("Ritning", "ritning"),
    ("Handskrivet dokument", "handskrivet_dokument"),
    ("Övrigt", "övrigt"),
]


# Default participant role per event type
EVENT_TYPE_ROLES: dict[str, str] = {
    "adoption": "adopterad",
    "adoption_ended": "adopterad",
    "foster_home": "fosterbarn",
    "foster_home_ended": "fosterbarn",
    "baptism": "döpt",
    "birth": "född",
    "blessing": "välsignad",
    "burial": "begravd",
    "census": "folkbokförd",
    "confirmation": "konfirmand",
    "cremation": "kremerad",
    "death": "avliden",
    "emigration": "emigrant",
    "first_communion": "kommunikant",
    "flytt": "huvudperson",
    "gender_correction": "huvudperson",
    "graduation": "examinerad",
    "immigration": "immigrant",
    "name_change": "huvudperson",
    "retirement": "pensionär",
    "will": "testator",
    "custom_individual_event": "huvudperson",
    "divorce": "make/maka",
    "divorce_filed": "make/maka",
    "engagement": "förlovad",
    "marriage": "make/maka",
    "custom_family_event": "deltagare",
}


# Parent role offered for each placement event type when the user adds an
# additional participant. The default role in EVENT_TYPE_ROLES is the child
# role (the auto-added subject); the parent added afterwards gets the role
# below. Foster placements take a foster parent, adoptive placements an
# adoptive parent.
PLACEMENT_PARENT_ROLES: dict[str, str] = {
    "foster_home": "fosterförälder",
    "foster_home_ended": "fosterförälder",
    "adoption": "adoptivförälder",
    "adoption_ended": "adoptivförälder",
}


def _suggested_participant_role(event_type: str) -> Optional[str]:
    """Role to pre-fill when adding a participant, or None.

    Placement types offer their parent role. Family types offer their default
    role from EVENT_TYPE_ROLES. Other types offer nothing.
    """
    parent_role = PLACEMENT_PARENT_ROLES.get(event_type)
    if parent_role:
        return parent_role
    if event_type in FAMILY_EVENT_TYPES:
        return EVENT_TYPE_ROLES.get(event_type)
    return None


# End→start type mapping for placement events. A Placement_End_Event closes a
# Placement_Start_Event of the mapped type (Requirement 2A.5). Kept local to the
# editor so the one-click orphan-end fix can build the matching start without a
# round-trip through the validators, while the validators remain the single
# source of truth for orphan DETECTION.
PLACEMENT_END_TO_START: dict[str, str] = {
    "foster_home_ended": "foster_home",
    "adoption_ended": "adoption",
}


def is_plausible_parent(
    candidate_birth_year: int | None,
    candidate_death_year: int | None,
    child_birth_year: int | None,
) -> bool:
    """Decide whether a candidate may plausibly be a child's parent.

    Pure, Qt-free predicate over the year portions of birth/death dates
    (Requirement 1B.6-1B.9). Returns False only when KNOWN dates prove the
    candidate cannot be the child's parent:

    - When ``child_birth_year`` is None no judgement is possible, so every
      candidate is plausible (Requirement 1B.9).
    - Exclude when the candidate's known birth year is not strictly earlier
      than the child's birth year; a parent must be strictly older, i.e. any
      positive gap (Requirement 1B.6).
    - Exclude when the candidate's known death year is earlier than the
      child's birth year; the candidate died before the child was born
      (Requirement 1B.7).
    - Otherwise plausible. Unknown or partial dates never exclude a candidate
      (Requirement 1B.8).
    """
    if child_birth_year is None:
        return True
    if candidate_birth_year is not None and candidate_birth_year >= child_birth_year:
        return False
    if candidate_death_year is not None and candidate_death_year < child_birth_year:
        return False
    return True



class _LifeYearIndex:
    """Persons by id and their birth and death years, built in one pass.

    Gives the same answers as scanning the project for every person:
    ``person`` is the first person with the id, and ``year`` comes from the
    first event of that type (in project order) that has the person as a
    participant, so a first event without a usable year gives "" even when a
    later one has a year (as ``EventEditor._person_event_year`` does).
    """

    _TYPES = ("birth", "death")

    def __init__(self, project_data: ProjectData) -> None:
        self._persons: dict[str, Person] = {}
        for person in project_data.persons:
            self._persons.setdefault(person.id, person)
        self._years: dict[tuple[str, str], str] = {}
        for event in project_data.events:
            if event.type not in self._TYPES:
                continue
            year: str | None = None
            for participant in event.participants:
                key = (participant.person_id, event.type)
                if key not in self._years:
                    if year is None:
                        year = display_year(event.date) or ""
                    self._years[key] = year

    def person(self, person_id: str) -> "Person | None":
        return self._persons.get(person_id)

    def year(self, person_id: str, event_type: str) -> str:
        return self._years.get((person_id, event_type), "")

class EventEditor(EditorRegistryParticipant, QWidget):
    """Editor widget for Event records.

    Displays and edits an Event record with type selection, participants,
    date with precision, place reference, source references with quality
    levels, and linked media items.

    When opened with a subject_person_id, individual events automatically
    include that person as the sole participant. For family events (marriage,
    divorce, etc.), a second participant can be added.

    Signals:
        save_requested: Emitted when the user saves successfully.
        cancel_requested: Emitted when the user cancels editing.

    Args:
        project_data: The current project data containing all entities.
        event: Optional existing Event to edit. If None, creates a new event.
        subject_person_id: Optional person ID to auto-add as participant.
        parent: Optional parent widget.
    """

    save_requested = Signal()
    cancel_requested = Signal()

    def __init__(
        self,
        project_data: ProjectData,
        event: Optional[Event] = None,
        subject_person_id: Optional[str] = None,
        parent: QWidget | None = None,
        project_folder: Path | None = None,
        photo_service: "Optional[PhotoService]" = None,
        registry: EditorRegistry | None = None,
    ) -> None:
        """Initialise the event editor.

        Args:
            project_data: The current project data containing all entities.
            event: Optional existing Event to edit. If None, creates a new event.
            subject_person_id: Optional person ID to auto-add as participant.
            parent: Optional parent widget.
            project_folder: Optional path to the project folder for media operations.
            photo_service: Optional PhotoService for photo management operations.
        """
        super().__init__(parent)
        self._join_registry(registry, "Händelseredigerare")

        self._project_data = project_data
        self._event = event
        self._subject_person_id = subject_person_id
        self._project_folder = project_folder
        self._photo_service = photo_service
        self._saved_event: Optional[Event] = None
        # Tracks the parent role the editor last auto-offered in the role input,
        # so a stale suggestion can be replaced when the placement type changes
        # without clobbering a role the user typed.
        self._offered_parent_role: Optional[str] = None
        # True while the loaded event has an unparsed date that the form shows
        # read-only; an empty date field then means "keep it".
        self._loaded_unparsed: bool = False
        # The (label, person id) rows the participant person combo was last
        # filled with, so an unchanged list is not rebuilt.
        self._participant_combo_rows: list[tuple[str, str]] = []

        # Set up UI inside a scroll area so content is accessible even in
        # smaller windows (edit mode shows all sections simultaneously).
        from PySide6.QtWidgets import QScrollArea

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        scroll_area = QScrollArea(self)
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QScrollArea.Shape.NoFrame)

        inner_widget = QWidget()
        self._ui = Ui_EventEditor()
        self._ui.setupUi(inner_widget)
        scroll_area.setWidget(inner_widget)

        outer_layout.addWidget(scroll_area)
        self._scroll_area = scroll_area
        self._outer_layout = outer_layout

        self._replace_participant_person_combo()
        self._setup_tables()
        self._setup_date_section()
        self._setup_from_place_section()
        self._populate_combos()
        self._setup_reference_paste()
        self._setup_new_place_button()
        self._setup_aspect_checkboxes()
        self._setup_photo_section()
        self._setup_event_media_section()
        self._setup_research_section()
        self._setup_event_notes_section()
        self._setup_source_note_editing()
        # After the sections above, which insert themselves before the status label.
        self._move_save_bar_below_scroll_area()
        self._connect_signals()

        # Hide the old "Media" section from the .ui file (replaced by Foton + Annan media)
        self._ui.media_group.setVisible(False)

        self._update_type_specific_fields()

        if self._event is not None:
            self._load_event()
        elif self._subject_person_id:
            # Pre-add the subject as a participant for new events
            self._add_participant_row(
                Participant(person_id=self._subject_person_id, role="huvudperson")
            )
            self._update_participants_visibility()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def saved_event(self) -> Optional[Event]:
        """The saved Event result, or None if not yet saved."""
        return self._saved_event

    def get_event(self) -> Optional[Event]:
        """Return the saved event, or None if save was not performed.

        Returns:
            The Event object if save was successful, None otherwise.
        """
        return self._saved_event

    # ------------------------------------------------------------------
    # Private: setup
    # ------------------------------------------------------------------

    def _setup_event_notes_section(self) -> None:
        """Add the "Anteckning om händelsen" field: one note for the whole event.

        It sits above the source references, whose notes are about one
        citation each.
        """
        self._event_notes_group = QGroupBox("Anteckning om händelsen", self._ui.main_layout.parentWidget())
        group_layout = QVBoxLayout(self._event_notes_group)
        self._event_notes_edit = QPlainTextEdit(self._event_notes_group)
        self._event_notes_edit.setPlaceholderText(
            "Valfri anteckning om händelsen i sin helhet"
        )
        # Room for about four lines; the field grows with the window.
        line_height = self._event_notes_edit.fontMetrics().lineSpacing()
        self._event_notes_edit.setMinimumHeight(line_height * 4 + 16)
        group_layout.addWidget(self._event_notes_edit)

        main_layout = self._ui.main_layout
        main_layout.insertWidget(
            main_layout.indexOf(self._ui.sources_group), self._event_notes_group
        )

    def _setup_source_note_editing(self) -> None:
        """Let the user read and edit the whole note of a källhänvisning.

        The table shows a note on one line, cut off when it is long. The note
        opens in a multi-line dialog from the "Redigera anteckning" button or
        by double-clicking its cell, and the whole text is the cell's tooltip.
        """
        self._edit_source_note_button = QPushButton("Redigera anteckning")
        self._edit_source_note_button.setToolTip(
            "Visa och redigera hela anteckningen för vald källhänvisning"
        )
        self._edit_source_note_button.setEnabled(False)
        layout = self._ui.sources_buttons_layout
        # Before the stretch at the end, next to "Öppna källa".
        layout.insertWidget(layout.count() - 1, self._edit_source_note_button)
        self._edit_source_note_button.clicked.connect(self._on_edit_source_note)
        self._ui.sources_table.itemSelectionChanged.connect(
            lambda: self._edit_source_note_button.setEnabled(
                bool(self._ui.sources_table.selectedItems())
            )
        )
        self._ui.sources_table.cellDoubleClicked.connect(
            self._on_source_table_double_clicked
        )

    def _on_source_table_double_clicked(self, row: int, column: int) -> None:
        """Open the note editor when the note cell of a row is double-clicked."""
        if column == _NOTE_COLUMN:
            self._edit_source_note(row)

    def _on_edit_source_note(self) -> None:
        """Open the note of the selected källhänvisning in the note editor."""
        selected = self._ui.sources_table.selectedItems()
        if not selected:
            self._update_status("Välj en källhänvisning att redigera anteckningen för.")
            return
        self._edit_source_note(selected[0].row())

    def _edit_source_note(self, row: int) -> None:
        """Show the whole note of ``row`` in a dialog and store the edited text."""
        from slaktbusken.ui.dialogs.note_edit_dialog import NoteEditDialog

        source_item = self._ui.sources_table.item(row, 0)
        heading = source_item.text() if source_item is not None else ""
        dialog = NoteEditDialog(
            "Anteckning om källhänvisning",
            self._row_note(row),
            heading=heading,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._set_row_note(row, dialog.text)
        self._clear_status()

    def _row_note(self, row: int) -> str:
        """The whole note of a källhänvisning row (the cell shows it on one line)."""
        item = self._ui.sources_table.item(row, _NOTE_COLUMN)
        if item is None:
            return ""
        stored = item.data(Qt.ItemDataRole.UserRole)
        return stored if isinstance(stored, str) else item.text()

    def _set_row_note(self, row: int, note: str) -> None:
        """Store ``note`` in a row; the cell shows one line and the tooltip all of it."""
        item = self._ui.sources_table.item(row, _NOTE_COLUMN)
        if item is None:
            return
        item.setData(Qt.ItemDataRole.UserRole, note)
        item.setText(" ".join(note.split()))
        item.setToolTip(note)

    def _move_save_bar_below_scroll_area(self) -> None:
        """Put the status message and the Spara/Avbryt buttons outside the scroll area.

        The generated form places them last in the scrolling content, so they
        were out of sight until the user scrolled to the bottom. They now sit in
        a bar under the scroll area, always visible, like the buttons of the
        Boende dialog.
        """
        ui = self._ui
        content_layout = ui.main_layout
        content_layout.removeWidget(ui.status_label)
        content_layout.removeItem(ui.buttons_layout)
        ui.buttons_layout.setParent(None)  # a layout can only have one parent

        self._save_bar = QWidget(self)
        bar_layout = QVBoxLayout(self._save_bar)
        bar_layout.setContentsMargins(9, 4, 9, 9)
        bar_layout.addWidget(ui.status_label)
        bar_layout.addLayout(ui.buttons_layout)
        self._outer_layout.addWidget(self._save_bar)

    def _setup_tables(self) -> None:
        """Configure table appearances and sizing."""
        # Participants table
        table = self._ui.participants_table
        table.horizontalHeader().setStretchLastSection(True)
        table.setEditTriggers(table.EditTrigger.NoEditTriggers)
        # Size the table from actual row metrics so several participants
        # (e.g. a foster child plus both foster parents) are all visible at
        # once without scrolling. The old hard cap of 100px only showed a
        # single data row.
        row_height = table.verticalHeader().defaultSectionSize()
        header_height = table.horizontalHeader().height()
        frame = 2 * table.frameWidth()
        # Show ~4 data rows plus the header by default.
        table.setMinimumHeight(row_height * 4 + header_height + frame)
        # Allow growth up to ~8 rows for busier events without dominating the
        # dialog.
        table.setMaximumHeight(row_height * 8 + header_height + frame)

        # Sources table — give it more room so entries are readable
        table = self._ui.sources_table
        table.horizontalHeader().setStretchLastSection(True)
        table.setEditTriggers(table.EditTrigger.NoEditTriggers)
        # Tall enough to show _SOURCE_VISIBLE_ROWS sources at once. A row holds
        # the "Gäller" combo box, so it must be at least as tall as that.
        probe = QComboBox(table)
        combo_height = probe.sizeHint().height()
        probe.setParent(None)
        probe.deleteLater()
        row_height = max(table.verticalHeader().defaultSectionSize(), combo_height)
        table.verticalHeader().setDefaultSectionSize(row_height)
        table.setMinimumHeight(
            row_height * _SOURCE_VISIBLE_ROWS
            + table.horizontalHeader().height()
            + 2 * table.frameWidth()
            + table.horizontalScrollBar().sizeHint().height()
        )
        # Set column widths: Källa gets more space, Kvalitet and Anteckning narrower
        header = table.horizontalHeader()
        header.resizeSection(0, 300)
        header.resizeSection(1, 80)
        # "Gäller": which part of the event the citation supports.
        table.setColumnCount(_CONTEXT_COLUMN + 1)
        table.setHorizontalHeaderItem(_CONTEXT_COLUMN, QTableWidgetItem("Gäller"))
        header.resizeSection(2, 160)

    def _setup_date_section(self) -> None:
        """Add the qualifier, range-end, calendar and unparsed-date widgets.

        The old precision combo is superseded by the qualifier: its
        "approximate" choice is the qualifier "Ungefär" (``about``). The combo
        stays in the generated UI but is hidden and no longer read.
        """
        self._ui.date_precision_label.setVisible(False)
        self._ui.date_precision_combo.setVisible(False)

        layout = self._ui.date_group_layout
        group = self._ui.date_group

        self._date_qualifier_combo = QComboBox(group)
        for label, key in DATE_QUALIFIER_CHOICES:
            self._date_qualifier_combo.addItem(label, key)
        self._date_qualifier_combo.setToolTip("Hur säkert datumet är")

        self._date_to_label = QLabel("till:", group)
        self._date_to_input = QLineEdit(group)
        self._date_to_input.setMaxLength(10)
        self._date_to_input.setPlaceholderText("ÅÅÅÅ-MM-DD")

        self._date_calendar_combo = QComboBox(group)
        for label, key in DATE_CALENDAR_CHOICES:
            self._date_calendar_combo.addItem(label, key)
        self._date_calendar_combo.setToolTip("Kalender som datumet är skrivet i")

        layout.addWidget(self._date_qualifier_combo)
        layout.addWidget(self._date_to_label)
        layout.addWidget(self._date_to_input)
        layout.addWidget(self._date_calendar_combo)
        self._date_qualifier_combo.currentIndexChanged.connect(
            self._update_date_range_enabled
        )
        self._update_date_range_enabled()

        # Read-only notice for a date that the import could not interpret.
        self._unparsed_notice = QLabel(self._ui.date_group.parentWidget())
        self._unparsed_notice.setWordWrap(True)
        self._unparsed_notice.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._unparsed_notice.setVisible(False)
        main_layout = self._ui.main_layout
        main_layout.insertWidget(
            main_layout.indexOf(self._ui.date_group) + 1, self._unparsed_notice
        )

    def _update_date_range_enabled(self) -> None:
        """Enable the range-end field only for "Mellan" and "Från–till"."""
        is_range = self._date_qualifier_combo.currentData() in _RANGE_QUALIFIER_KEYS
        self._date_to_label.setEnabled(is_range)
        self._date_to_input.setEnabled(is_range)

    def _setup_from_place_section(self) -> None:
        """Add the "Från plats" selector, shown only for ``flytt`` events."""
        self._from_place_group = QGroupBox("Från plats")
        layout = QHBoxLayout(self._from_place_group)
        label = QLabel("Från plats:", self._from_place_group)
        self._from_place_combo = QComboBox(self._from_place_group)
        layout.addWidget(label)
        layout.addWidget(self._from_place_combo)
        main_layout = self._ui.main_layout
        main_layout.insertWidget(
            main_layout.indexOf(self._ui.place_group) + 1, self._from_place_group
        )
        self._from_place_group.setVisible(False)

    def _setup_reference_paste(self) -> None:
        """Add a paste-reference row below the source combo for matching by reference text.

        Inserts a layout with a label, text input, and a lookup button into
        the sources group, between the source selection row and the note row.
        """
        # Create the reference paste layout
        ref_layout = QHBoxLayout()
        ref_label = QLabel("Referens:", self._ui.sources_group)
        self._ref_paste_input = QLineEdit(self._ui.sources_group)
        self._ref_paste_input.setPlaceholderText(
            "Klistra in referenstext för att söka efter källa"
        )
        self._ref_lookup_button = QPushButton("Sök", self._ui.sources_group)
        ref_layout.addWidget(ref_label)
        ref_layout.addWidget(self._ref_paste_input)
        ref_layout.addWidget(self._ref_lookup_button)

        # Insert after the source_edit_layout (source combo row)
        # The sources_group_layout order is: table, source_edit_layout, source_note_layout, buttons
        # We insert the reference paste layout at index 2 (after source_edit_layout)
        self._ui.sources_group_layout.insertLayout(2, ref_layout)

    def _setup_aspect_checkboxes(self) -> None:
        """Create the aspect checkboxes section in the sources group.

        Adds a horizontal layout with checkboxes for the aspects relevant
        to the current event type. The checkboxes are shown when a source
        row is selected in the sources table, and update the stored aspects
        for that row when toggled.
        """
        self._aspect_checkboxes: list[QCheckBox] = []
        self._aspect_checkbox_layout = QHBoxLayout()
        self._aspect_checkbox_layout.setContentsMargins(0, 4, 0, 4)

        aspect_label = QLabel("Aspekter:", self._ui.sources_group)
        self._aspect_checkbox_layout.addWidget(aspect_label)

        # Spacer at the end
        self._aspect_checkbox_layout.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )

        # Insert after the sources_table (index 1, after the table at index 0)
        self._ui.sources_group_layout.insertLayout(1, self._aspect_checkbox_layout)

        # Initially hidden until a source row is selected
        self._set_aspect_checkboxes_visible(False)

    def _setup_new_place_button(self) -> None:
        """Add a 'Ny plats' button next to the place combo.

        Inserts a button into the place group layout that opens the place
        editor to create a new place when the desired place is not in the list.
        """
        self._new_place_button = QPushButton("Ny plats...", self._ui.place_group)
        # Add the button to the place group layout (after the place combo)
        self._ui.place_group_layout.addWidget(self._new_place_button)

    def _setup_research_section(self) -> None:
        """Add a compact "Forskning" section for cases linked to this event.

        Opening or creating a case goes through the application and leaves this
        editor, with its unsaved changes, open underneath. A new event has no id
        yet, so the section asks the user to save first.
        """
        self._research_section = ResearchSection(
            self._project_data,
            "event",
            lambda: self._event.id if self._event is not None else None,
        )
        main_layout = self._ui.main_layout
        status_index = main_layout.indexOf(self._ui.status_label)
        main_layout.insertWidget(status_index, self._research_section)

    def _setup_photo_section(self) -> None:
        """Create the "Foton" section for death/funeral events.

        Uses PhotoSectionWidget in event mode with buttons:
        "Lägg till foto", "Redigera foto", "Ta bort foto".
        The section is inserted into the main layout before the status label.
        Visibility is controlled by _update_type_specific_fields.
        """
        from slaktbusken.ui.widgets.photo_section_widget import PhotoSectionWidget

        self._photo_section: Optional[PhotoSectionWidget] = None

        # Group box for the photo section
        self._photo_group = QGroupBox("Foton")
        self._photo_section_layout = QVBoxLayout(self._photo_group)

        # Insert into main layout before the status label
        main_layout = self._ui.main_layout
        status_index = main_layout.indexOf(self._ui.status_label)
        main_layout.insertWidget(status_index, self._photo_group)

        # Initially hidden (toggled by _update_type_specific_fields)
        self._photo_group.setVisible(False)

    def _setup_event_media_section(self) -> None:
        """Create the "Annan media" section for non-photo media.

        Builds a QGroupBox with:
        - A list showing currently linked non-photo event media items
        - "Lägg till media", "Redigera media", "Visa media", "Ta bort media" buttons
        """
        self._event_media_service = EventMediaService(self._project_data)
        self._event_media_items: list[MediaItem] = []

        # Group box
        self._event_media_group = QGroupBox("Annan media")
        event_media_layout = QVBoxLayout(self._event_media_group)

        # List of linked media items
        self._event_media_list = QListWidget(self._event_media_group)
        self._event_media_list.setMaximumHeight(120)
        event_media_layout.addWidget(self._event_media_list)

        # Buttons
        buttons_layout = QHBoxLayout()
        self._event_media_add_button = QPushButton(
            "Lägg till media", self._event_media_group
        )
        buttons_layout.addWidget(self._event_media_add_button)

        self._event_media_edit_button = QPushButton(
            "Redigera media", self._event_media_group
        )
        self._event_media_edit_button.setEnabled(False)
        buttons_layout.addWidget(self._event_media_edit_button)

        self._event_media_view_button = QPushButton(
            "Visa media", self._event_media_group
        )
        self._event_media_view_button.setEnabled(False)
        buttons_layout.addWidget(self._event_media_view_button)

        self._event_media_remove_button = QPushButton(
            "Ta bort media", self._event_media_group
        )
        self._event_media_remove_button.setEnabled(False)
        buttons_layout.addWidget(self._event_media_remove_button)
        buttons_layout.addItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )
        event_media_layout.addLayout(buttons_layout)

        # Insert into main layout before the status label
        main_layout = self._ui.main_layout
        status_index = main_layout.indexOf(self._ui.status_label)
        main_layout.insertWidget(status_index, self._event_media_group)

        # Initially visible (shown for all event types)
        self._event_media_group.setVisible(True)

        # Connect signals
        self._event_media_add_button.clicked.connect(self._on_event_media_add)
        self._event_media_edit_button.clicked.connect(self._on_event_media_edit)
        self._event_media_view_button.clicked.connect(self._on_event_media_view)
        self._event_media_remove_button.clicked.connect(
            self._on_event_media_remove
        )
        self._event_media_list.currentRowChanged.connect(
            self._on_event_media_selection_changed
        )

    def _replace_participant_person_combo(self) -> None:
        """Swap the generated participant person combo for a SearchComboBox."""
        old = self._ui.participant_person_combo
        layout = self._ui.participant_edit_layout
        new = SearchComboBox(old.parentWidget())
        new.setObjectName(old.objectName())
        new.setSizePolicy(old.sizePolicy())
        new.setToolTip(old.toolTip())
        index = layout.indexOf(old)
        layout.insertWidget(index, new)
        layout.removeWidget(old)
        old.setParent(None)
        old.deleteLater()
        self._ui.participant_person_combo = new

    def _populate_combos(self) -> None:
        """Fill combo boxes with available options from project data."""
        # Event type combo (Swedish labels, English keys as data)
        self._ui.type_combo.clear()
        for event_type in order_event_types(ALL_EVENT_TYPES):
            self._ui.type_combo.addItem(get_event_type_label(event_type), event_type)

        # Person combo for participants (candidate list, possibly filtered to
        # plausible parents when adding a Parent_Role to a placement event).
        self._refresh_participant_person_combo()

        # Place combo (full hierarchy, sorted alphabetically, searchable)
        self._fill_place_combo(self._ui.place_combo)
        self._fill_place_combo(self._from_place_combo)

        # Source combo (searchable, sorted alphabetically by title)
        self._ui.source_combo.clear()
        self._ui.source_combo.setEditable(True)
        self._ui.source_combo.setInsertPolicy(self._ui.source_combo.InsertPolicy.NoInsert)
        self._ui.source_combo.addItem("", "")
        sources_sorted = sorted(
            self._project_data.sources,
            key=lambda s: (s.title or "").lower(),
        )
        source_titles: list[str] = []
        for source in sources_sorted:
            display = self._format_source_display(source)
            self._ui.source_combo.addItem(display, source.id)
            source_titles.append(display)
        # Add substring completer for searching
        completer = QCompleter(source_titles, self._ui.source_combo)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._ui.source_combo.setCompleter(completer)

        # Media combo
        self._ui.media_combo.clear()
        self._ui.media_combo.addItem("", "")
        for media_item in self._project_data.media:
            display = media_item.title or media_item.file or media_item.id
            self._ui.media_combo.addItem(display, media_item.id)

        # Source quality combo (Swedish labels, English keys as data)
        self._ui.source_quality_combo.clear()
        self._ui.source_quality_combo.addItem("Primär", "primary")
        self._ui.source_quality_combo.addItem("Sekundär", "secondary")
        self._ui.source_quality_combo.addItem("Tertiär", "tertiary")

    def _fill_place_combo(self, combo: QComboBox) -> None:
        """Fill ``combo`` with "(ingen plats)" and every place, searchable."""
        combo.clear()
        combo.setEditable(True)
        combo.setInsertPolicy(combo.InsertPolicy.NoInsert)
        combo.addItem("(ingen plats)", "")
        places_with_display: list[tuple[str, str]] = []
        for place in self._project_data.places:
            display = self._format_place_hierarchy(place)
            places_with_display.append((display, place.id))
        places_with_display.sort(key=lambda x: x[0].lower())
        place_names: list[str] = []
        for display, place_id in places_with_display:
            combo.addItem(display, place_id)
            place_names.append(display)
        # Substring completer for searching
        place_completer = QCompleter(place_names, combo)
        place_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        place_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        combo.setCompleter(place_completer)

    @staticmethod
    def _select_place(combo: QComboBox, place_id: str) -> None:
        """Select ``place_id`` in ``combo``; add a stand-in for a missing place.

        A dangling place id must not be dropped by opening and saving, so it
        gets its own entry instead of falling back to "(ingen plats)".
        """
        index = combo.findData(place_id)
        if index < 0:
            combo.addItem(f"(okänd plats: {place_id})", place_id)
            index = combo.findData(place_id)
        combo.setCurrentIndex(index)

    def _connect_signals(self) -> None:
        """Wire up UI signals to handler slots."""
        # Type change
        self._ui.type_combo.currentIndexChanged.connect(
            self._update_type_specific_fields
        )

        # Participants
        self._ui.add_participant_button.clicked.connect(self._on_add_participant)
        self._ui.remove_participant_button.clicked.connect(
            self._on_remove_participant
        )

        # Sources
        self._ui.add_source_button.clicked.connect(self._on_add_source)
        self._ui.remove_source_button.clicked.connect(self._on_remove_source)
        self._ui.open_source_button.clicked.connect(self._on_open_source)
        self._ui.sources_table.itemSelectionChanged.connect(
            self._on_sources_selection_changed
        )
        self._ref_lookup_button.clicked.connect(self._on_lookup_reference)
        self._ref_paste_input.returnPressed.connect(self._on_lookup_reference)

        # Place
        self._new_place_button.clicked.connect(self._on_new_place)

        # Media
        self._ui.add_media_button.clicked.connect(self._on_add_media)
        self._ui.remove_media_button.clicked.connect(self._on_remove_media)

        # Save/Cancel
        self._ui.save_button.clicked.connect(self._on_save)
        self._ui.cancel_button.clicked.connect(self._on_cancel)

    # ------------------------------------------------------------------
    # Private: type-specific fields visibility
    # ------------------------------------------------------------------

    def _update_type_specific_fields(self) -> None:
        """Show/hide type-specific fields based on current type selection.

        For individual events with a subject person, the participants section
        is hidden (person is added automatically). For family events, the
        participants section is shown so additional persons can be added.
        The "Foton" and "Annan media" sections are visible only for death
        and funeral events.
        """
        current_type = self._ui.type_combo.currentData() or ""

        # Custom type name: visible only for custom event types
        is_custom = current_type in CUSTOM_EVENT_TYPES
        self._ui.custom_type_label.setVisible(is_custom)
        self._ui.custom_type_input.setVisible(is_custom)

        # Cause of death: visible only for death events
        is_death = current_type == "death"
        self._ui.cause_of_death_label.setVisible(is_death)
        self._ui.cause_of_death_input.setVisible(is_death)

        # "Från plats" selector: only while the type is flytt. Hiding it never
        # touches the stored from_place (the form state keeps its value).
        self._from_place_group.setVisible(current_type == "flytt")

        # Photo and Annan media sections: visible for all event types
        self._event_media_group.setVisible(True)
        self._refresh_photo_section()

        # Update participants visibility
        self._update_participants_visibility()

        # Update aspect checkboxes for the new event type
        self._update_aspect_checkboxes_for_event_type()

    def _update_participants_visibility(self) -> None:
        """Show/hide the participants section based on event type and context.

        When a subject_person_id is set and the event is an individual type,
        the participants section is hidden since the person is implied.
        For family events, the section is shown for adding a second person.
        When editing an existing individual event with a single participant,
        the participants section is hidden (the sole participant is implicit).
        When editing an event with multiple participants, it is always shown.
        """
        current_type = self._ui.type_combo.currentData() or ""
        is_family_event = current_type in FAMILY_EVENT_TYPES
        is_placement_event = current_type in PLACEMENT_PARENT_ROLES

        if self._subject_person_id and not self._event:
            # New event from person editor: hide participants for individual
            # events, but show them for placement events so a foster/adoptive
            # parent can be added alongside the auto-added child subject.
            self._ui.participants_group.setVisible(is_family_event or is_placement_event)

            # For family and placement events, update the subject's role and
            # ensure they're added. For placement events the subject is the
            # child, so use the child role from EVENT_TYPE_ROLES
            # ("fosterbarn"/"adopterad").
            if is_family_event or is_placement_event:
                role = EVENT_TYPE_ROLES.get(current_type, "deltagare")
                # Preserve any additional (parent) participants already added;
                # only re-role the subject row.
                extras = [
                    Participant(
                        person_id=self._ui.participants_table.item(r, 0).data(
                            Qt.ItemDataRole.UserRole
                        ),
                        role=self._ui.participants_table.item(r, 1).text(),
                    )
                    for r in range(self._ui.participants_table.rowCount())
                    if self._ui.participants_table.item(r, 0).data(
                        Qt.ItemDataRole.UserRole
                    )
                    != self._subject_person_id
                ]
                self._ui.participants_table.setRowCount(0)
                self._add_participant_row(
                    Participant(person_id=self._subject_person_id, role=role)
                )
                for extra in extras:
                    self._add_participant_row(extra)
        elif self._event and not is_family_event:
            # Editing an individual event: hide participants if only one
            # (the sole participant is implicit — it's the person being edited),
            # except for placement events where a parent participant is expected.
            has_multiple = self._ui.participants_table.rowCount() > 1
            self._ui.participants_group.setVisible(has_multiple or is_placement_event)
        else:
            # Family events or standalone: always show participants
            self._ui.participants_group.setVisible(True)

        # Offer the correct parent role for placement events so the "add
        # participant" flow suggests "fosterförälder"/"adoptivförälder".
        self._offer_placement_parent_role()

        # The type (and thus whether/what to filter) may have changed; rebuild
        # the parent-candidate list. This only touches the PERSON combo, never
        # the role input, so it does not clobber the role suggestion above.
        self._refresh_participant_person_combo()

    def _offer_placement_parent_role(self) -> None:
        """Pre-fill the participant role field with a suggested role.

        For a placement event type the additional participant the user adds is a
        parent, so offer the matching Parent_Role ("fosterförälder" for foster
        types, "adoptivförälder" for adoptive types). For a family event type
        offer its default role from EVENT_TYPE_ROLES. The suggestion is only
        written when the role input is empty or holds a previous suggestion.
        The user remains free to override it.
        """
        current_type = self._ui.type_combo.currentData() or ""
        parent_role = _suggested_participant_role(current_type)
        current_text = self._ui.participant_role_input.text().strip()

        # The field is "available" for a suggestion when it is empty or still
        # holds the role this editor offered previously (a stale suggestion from
        # another placement type). A role the user typed is never overwritten.
        is_available = current_text == "" or current_text == self._offered_parent_role

        if parent_role and is_available:
            self._ui.participant_role_input.setText(parent_role)
            self._offered_parent_role = parent_role
        elif not parent_role and current_text == self._offered_parent_role:
            # Left a placement type: drop our stale suggestion.
            self._ui.participant_role_input.clear()
            self._offered_parent_role = None

    # ------------------------------------------------------------------
    # Private: parent-candidate plausibility filtering
    # ------------------------------------------------------------------

    def _current_placement_child_birth_year(self) -> int | None:
        """Return the child's birth year for plausibility filtering, or None.

        Returns the birth year (int) of the Child_Role participant of the
        current placement event when one is present and its birth year is
        known; otherwise None, which disables filtering (Requirement 1B.9).

        The current type must be a placement type. The child is the
        participant whose role equals the Child_Role for that type
        (``fosterbarn`` for foster, ``adopterad`` for adoptive) as read from
        the participants table. As a fallback, when the table has not yet been
        populated but a subject is set, the subject is treated as the child.
        The birth year reuses the existing year-derivation helper.
        """
        current_type = self._ui.type_combo.currentData() or ""
        if current_type not in PLACEMENT_PARENT_ROLES:
            return None

        child_role = EVENT_TYPE_ROLES.get(current_type)
        child_person_id: str | None = None

        table = self._ui.participants_table
        for row in range(table.rowCount()):
            person_item = table.item(row, 0)
            role_item = table.item(row, 1)
            if person_item is None or role_item is None:
                continue
            if role_item.text() == child_role:
                child_person_id = person_item.data(Qt.ItemDataRole.UserRole)
                break

        # Fallback: no child row found yet, but the subject is the child for a
        # new placement event opened from the person editor.
        if child_person_id is None and self._subject_person_id:
            child_person_id = self._subject_person_id

        if not child_person_id:
            return None

        return self._year_text_to_int(
            self._person_event_year(child_person_id, "birth")
        )

    @staticmethod
    def _year_text_to_int(year_text: str) -> int | None:
        """Convert a four-digit year string to an int, or None when empty."""
        return int(year_text) if year_text else None

    def _refresh_participant_person_combo(self) -> None:
        """Rebuild the participant person combo, filtering implausible parents.

        Keeps the combo structure unchanged: a leading empty ``("", "")`` entry
        followed by one item per person (display label from
        ``_get_person_display``, person id as data), and resets the selection to
        the leading empty entry.

        Filtering applies ONLY when the current type is a placement type, a
        Child_Role participant is present, and the child's birth year is known.
        In that case any person failing ``is_plausible_parent`` is skipped
        (Requirements 1B.6, 1B.7, 1B.10). In every other case the full person
        list is shown exactly as before (Requirement 1B.9). The Child_Role
        picker is never filtered because filtering only engages once a child is
        present in the table.
        """
        child_birth_year = self._current_placement_child_birth_year()

        # One pass over persons and events for the whole list. Looking each
        # person's birth and death up in the event list separately made this
        # quadratic (persons x events) and took most of a minute for a project
        # with a few thousand persons. The index is built per call, so it always
        # reflects the current project data.
        index = _LifeYearIndex(self._project_data)
        rows: list[tuple[str, str]] = []
        for person in self._project_data.persons:
            if child_birth_year is not None:
                candidate_birth = self._year_text_to_int(index.year(person.id, "birth"))
                candidate_death = self._year_text_to_int(index.year(person.id, "death"))
                if not is_plausible_parent(
                    candidate_birth, candidate_death, child_birth_year
                ):
                    continue
            rows.append((self._get_person_display(person.id, index), person.id))

        # Swedish order on the display label, person id as tiebreak.
        rows = sort_by_display_text(rows, lambda r: r[0], lambda r: r[1])

        combo = self._ui.participant_person_combo
        # Most refreshes (a type change, the repeated calls while the editor is
        # built) produce the same list; refilling thousands of items then only
        # costs time.
        if rows != self._participant_combo_rows or combo.count() != len(rows) + 1:
            combo.clear()
            combo.addItem("", "")
            for display, person_id in rows:
                combo.addItem(display, person_id)
            self._participant_combo_rows = rows
        combo.setCurrentIndex(0)

    # ------------------------------------------------------------------
    # Private: load event data
    # ------------------------------------------------------------------

    def _load_event(self) -> None:
        """Populate all fields from the current event."""
        if self._event is None:
            return

        # Type
        type_index = self._ui.type_combo.findData(self._event.type)
        if type_index >= 0:
            self._ui.type_combo.setCurrentIndex(type_index)

        # Custom type name
        if self._event.custom_type_name:
            self._ui.custom_type_input.setText(self._event.custom_type_name)

        # Cause of death
        if self._event.cause_of_death:
            self._ui.cause_of_death_input.setText(self._event.cause_of_death)

        # Note about the whole event
        self._event_notes_edit.setPlainText(self._event.notes)

        # Participants
        for participant in self._event.participants:
            self._add_participant_row(participant)

        # Date
        self._load_date(self._event.date)

        # Place and from-place
        if self._event.place:
            self._select_place(self._ui.place_combo, self._event.place.place_id)
        if self._event.from_place:
            self._select_place(
                self._from_place_combo, self._event.from_place.place_id
            )

        # Source refs of the event, its date, its place and its from-place
        for citation in event_citations(self._event):
            self._add_source_row(citation.ref, citation.context)

        # Media
        for media_id in self._event.media_ids:
            self._add_media_item(media_id)

        # Load event media (photos and non-photo media) for all event types
        self._refresh_photo_section()
        self._load_event_media()

        # setCurrentIndex above fires the type handler only when the index
        # changes; offer the role explicitly so an edited family event gets it.
        self._offer_placement_parent_role()

    def _load_date(self, date: Optional[DateValue]) -> None:
        """Show ``date`` in the date widgets as ``DateFormState.from_date`` sees it."""
        self._loaded_unparsed = False
        self._unparsed_notice.setVisible(False)
        if date is None:
            return
        state = DateFormState.from_date(date)
        self._ui.date_value_input.setToolTip(format_date_sv(date))

        if effective_qualifier(date) == "unparsed":
            # Read-only: the original text and an explanation; a new date typed
            # into the field replaces it, an empty field keeps it.
            self._loaded_unparsed = True
            text = UNPARSED_DATE_EXPLANATION_SV.format(
                text=(date.original_text or "").strip()
            )
            self._unparsed_notice.setText(f"<b>{UNPARSED_DATE_TITLE_SV}</b><br>{_escape(text)}")
            self._unparsed_notice.setVisible(True)
            self._ui.date_value_input.setPlaceholderText(
                "Ange ett nytt datum för att ersätta det"
            )
            return

        self._ui.date_value_input.setText(state.text)
        index = self._date_qualifier_combo.findData(state.qualifier)
        if index < 0 and state.qualifier == "interpreted":
            # Not offered for new dates, but a loaded one must stay shown as is.
            self._date_qualifier_combo.addItem("Tolkat", "interpreted")
            index = self._date_qualifier_combo.findData("interpreted")
        if index >= 0:
            self._date_qualifier_combo.setCurrentIndex(index)
        self._date_to_input.setText(state.value_to or "")
        calendar_index = self._date_calendar_combo.findData(state.calendar)
        if calendar_index >= 0:
            self._date_calendar_combo.setCurrentIndex(calendar_index)
        self._update_date_range_enabled()

    # ------------------------------------------------------------------
    # Private: participants management
    # ------------------------------------------------------------------

    def _add_participant_row(self, participant: Participant) -> None:
        """Append a participant row to the table.

        Args:
            participant: The Participant to display.
        """
        table = self._ui.participants_table
        row = table.rowCount()
        table.insertRow(row)

        person_display = self._get_person_display(participant.person_id)
        person_item = QTableWidgetItem(person_display)
        person_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
        person_item.setData(Qt.ItemDataRole.UserRole, participant.person_id)

        role_item = QTableWidgetItem(participant.role)
        role_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)

        table.setItem(row, 0, person_item)
        table.setItem(row, 1, role_item)

    def _on_add_participant(self) -> None:
        """Add a new participant from the edit fields."""
        person_id = self._ui.participant_person_combo.currentData()
        role = self._ui.participant_role_input.text().strip()

        if not person_id:
            self._update_status("Välj en person.")
            return

        if not role:
            self._update_status("Ange en roll för deltagaren.")
            return

        participant = Participant(person_id=person_id, role=role)
        self._add_participant_row(participant)
        self._ui.participant_role_input.clear()
        # Re-offer the placement parent role so adding a second parent is easy.
        self._offer_placement_parent_role()
        # Adding this row may have introduced (or changed) the child used for
        # plausibility filtering; rebuild the parent-candidate list. This also
        # resets the person combo to the leading empty entry.
        self._refresh_participant_person_combo()
        self._clear_status()

    def _on_remove_participant(self) -> None:
        """Remove the currently selected participant."""
        selected = self._ui.participants_table.selectedItems()
        if not selected:
            self._update_status("Välj en deltagare att ta bort.")
            return

        row = selected[0].row()
        self._ui.participants_table.removeRow(row)
        # Removing a row may have removed the child used for plausibility
        # filtering; rebuild the parent-candidate list accordingly.
        self._refresh_participant_person_combo()
        self._clear_status()

    # ------------------------------------------------------------------
    # Private: source references management
    # ------------------------------------------------------------------

    def _add_source_row(
        self,
        source_ref: SourceRef,
        context: CitationContext = CitationContext.EVENT,
    ) -> None:
        """Append a source reference row to the table.

        Args:
            source_ref: The SourceRef to display.
            context: What the citation applies to (the "Gäller" column).
        """
        table = self._ui.sources_table
        row = table.rowCount()
        table.insertRow(row)

        source_display = self._get_source_display(source_ref.source_id)
        source_item = QTableWidgetItem(source_display)
        source_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
        source_item.setData(Qt.ItemDataRole.UserRole, source_ref.source_id)
        # Store aspects in UserRole+1
        source_item.setData(Qt.ItemDataRole.UserRole + 1, list(source_ref.aspects))

        quality_label = SOURCE_QUALITY_LABELS.get(source_ref.quality, source_ref.quality)
        quality_item = QTableWidgetItem(quality_label)
        quality_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
        quality_item.setData(Qt.ItemDataRole.UserRole, source_ref.quality)

        note_item = QTableWidgetItem()
        note_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)

        table.setItem(row, 0, source_item)
        table.setItem(row, 1, quality_item)
        table.setItem(row, _NOTE_COLUMN, note_item)
        self._set_row_note(row, source_ref.note)

        context_combo = QComboBox()
        for option in _CONTEXT_ORDER:
            context_combo.addItem(context_label_sv(option), option.value)
        context_combo.setCurrentIndex(
            context_combo.findData(CitationContext(context).value)
        )
        table.setCellWidget(row, _CONTEXT_COLUMN, context_combo)

    def _row_context(self, row: int) -> CitationContext:
        """The citation context chosen in the "Gäller" combo of ``row``."""
        combo = self._ui.sources_table.cellWidget(row, _CONTEXT_COLUMN)
        if combo is None:
            return CitationContext.EVENT
        return CitationContext(combo.currentData())

    def _on_add_source(self) -> None:
        """Add a new source reference from the edit fields."""
        source_id = self._ui.source_combo.currentData()
        quality = self._ui.source_quality_combo.currentData()
        note = self._ui.source_note_input.text().strip()

        if not source_id:
            self._update_status("Välj en källa.")
            return

        source_ref = SourceRef(source_id=source_id, quality=quality, note=note)
        self._add_source_row(source_ref, CitationContext.EVENT)
        self._ui.source_combo.setCurrentIndex(0)
        self._ui.source_quality_combo.setCurrentIndex(0)
        self._ui.source_note_input.clear()
        self._clear_status()

    def _on_remove_source(self) -> None:
        """Remove the currently selected source reference."""
        selected = self._ui.sources_table.selectedItems()
        if not selected:
            self._update_status("Välj en källhänvisning att ta bort.")
            return

        row = selected[0].row()
        self._ui.sources_table.removeRow(row)
        self._set_aspect_checkboxes_visible(False)
        self._clear_status()

    def _on_sources_selection_changed(self) -> None:
        """Enable/disable the 'Öppna källa' button based on table selection and update aspect checkboxes."""
        has_selection = bool(self._ui.sources_table.selectedItems())
        self._ui.open_source_button.setEnabled(has_selection)
        if has_selection:
            row = self._ui.sources_table.selectedItems()[0].row()
            self._load_aspects_for_row(row)
            self._set_aspect_checkboxes_visible(True)
        else:
            self._set_aspect_checkboxes_visible(False)

    def _on_open_source(self) -> None:
        """Open the SourceEditor with the currently selected source."""
        selected = self._ui.sources_table.selectedItems()
        if not selected:
            return

        row = selected[0].row()
        source_id = self._ui.sources_table.item(row, 0).data(Qt.ItemDataRole.UserRole)

        # Find the Source object
        source: Optional[Source] = None
        for s in self._project_data.sources:
            if s.id == source_id:
                source = s
                break

        if source is None:
            self._update_status("Kunde inte hitta källan.")
            return

        from slaktbusken.ui.editors.source_editor import SourceEditor

        dialog = QDialog(self)
        dialog.setWindowTitle("Källredigerare")
        dialog.setMinimumSize(800, 600)
        layout = QVBoxLayout(dialog)

        editor = SourceEditor(
            project_data=self._project_data,
            source=source,
            project_folder=self._project_folder,
            parent=dialog,
        )
        layout.addWidget(editor)
        editor.set_person_filter_available(False)

        editor.save_requested.connect(dialog.accept)
        editor.cancel_requested.connect(dialog.reject)

        dialog.exec()

        # If source was saved, update in project data
        if editor.saved_source is not None:
            saved = editor.saved_source
            for i, existing in enumerate(self._project_data.sources):
                if existing.id == saved.id:
                    self._project_data.sources[i] = saved
                    break
            # Update the display in the sources table
            source_display = self._get_source_display(saved.id)
            self._ui.sources_table.item(row, 0).setText(source_display)

    # ------------------------------------------------------------------
    # Private: source aspect checkboxes
    # ------------------------------------------------------------------

    def _set_aspect_checkboxes_visible(self, visible: bool) -> None:
        """Show or hide all aspect checkbox widgets.

        Args:
            visible: Whether the checkboxes should be visible.
        """
        for i in range(self._aspect_checkbox_layout.count()):
            item = self._aspect_checkbox_layout.itemAt(i)
            if item and item.widget():
                item.widget().setVisible(visible)

    def _update_aspect_checkboxes_for_event_type(self) -> None:
        """Rebuild aspect checkboxes based on the current event type.

        Clears existing checkboxes and creates new ones for the aspects
        relevant to the currently selected event type.
        """
        # Remove existing checkboxes (keep the label at index 0 and spacer at end)
        while len(self._aspect_checkboxes) > 0:
            cb = self._aspect_checkboxes.pop()
            self._aspect_checkbox_layout.removeWidget(cb)
            cb.deleteLater()

        # Get aspects for current event type
        event_type = self._ui.type_combo.currentData() or ""
        aspects = get_aspects_for_event_type(event_type)

        # Insert checkboxes before the spacer (which is the last item)
        spacer_index = self._aspect_checkbox_layout.count() - 1
        for aspect in aspects:
            label = ASPECT_LABELS.get(aspect, aspect)
            cb = QCheckBox(label, self._ui.sources_group)
            cb.setProperty("aspect_key", aspect)
            cb.toggled.connect(self._on_aspect_checkbox_toggled)
            self._aspect_checkbox_layout.insertWidget(spacer_index, cb)
            self._aspect_checkboxes.append(cb)
            spacer_index += 1

        # Hide if no source row is selected
        has_selection = bool(self._ui.sources_table.selectedItems())
        self._set_aspect_checkboxes_visible(has_selection)

    def _load_aspects_for_row(self, row: int) -> None:
        """Load stored aspects for the given row into the checkboxes.

        Args:
            row: The row index in the sources table.
        """
        # Get stored aspects from the source item's UserRole+1 data
        item = self._ui.sources_table.item(row, 0)
        if item is None:
            return
        stored_aspects = item.data(Qt.ItemDataRole.UserRole + 1) or []

        # Block signals while updating checkboxes to avoid feedback loops
        for cb in self._aspect_checkboxes:
            cb.blockSignals(True)
            aspect_key = cb.property("aspect_key")
            cb.setChecked(aspect_key in stored_aspects)
            cb.blockSignals(False)

    def _on_aspect_checkbox_toggled(self, _checked: bool) -> None:
        """Handle aspect checkbox state change.

        Updates the stored aspects for the currently selected source row.
        """
        selected = self._ui.sources_table.selectedItems()
        if not selected:
            return

        row = selected[0].row()
        # Collect currently checked aspects
        checked_aspects: list[str] = []
        for cb in self._aspect_checkboxes:
            if cb.isChecked():
                aspect_key = cb.property("aspect_key")
                checked_aspects.append(aspect_key)

        # Store in the source item (column 0) using UserRole+1
        item = self._ui.sources_table.item(row, 0)
        if item:
            item.setData(Qt.ItemDataRole.UserRole + 1, checked_aspects)

    def _on_lookup_reference(self) -> None:
        """Look up a source by pasted reference text.

        Searches existing sources for a match on reference_text, title,
        or provider_ref. If found, selects it in the source combo.
        If not found, offers to create a new source with the reference text.
        """
        ref_text = self._ref_paste_input.text().strip()
        if not ref_text:
            self._update_status("Klistra in en referenstext att söka efter.")
            return

        # Match on identity (the normalised reference text, the Arkiv Digital
        # AID and so on), not only on the pasted text, which the source editor
        # rewrites when it saves the source.
        identical = find_identical_source(self._project_data.sources, ref_text)
        best_match = identical or find_source_for_reference(
            self._project_data.sources, ref_text
        )

        if best_match is not None:
            if identical is not None:
                # The source is the one searched for: offer to complete it with
                # an Arkiv Digital / Riksarkivet ID it does not have yet.
                offer_missing_references(self, identical, ref_text)
            # Select in combo
            idx = self._ui.source_combo.findData(best_match.id)
            if idx >= 0:
                self._ui.source_combo.setCurrentIndex(idx)
            self._ref_paste_input.clear()
            self._clear_status()
        else:
            # Not found — offer to create a new source
            self._create_source_from_reference(ref_text)

    def _create_source_from_reference(self, reference_text: str) -> None:
        """Open the source editor to create a new source pre-filled with reference text.

        Sets the reference text in the editor, which triggers auto-parsing
        via _on_reference_text_changed to populate title, provider, source type,
        and structured reference fields.

        After the source is created, adds it to project data, updates the
        combo box, and selects it.

        Args:
            reference_text: The reference text to pre-fill in the new source.
        """
        from slaktbusken.ui.editors.source_editor import SourceEditor

        dialog = QDialog(self)
        dialog.setWindowTitle("Skapa ny källa")
        dialog.setMinimumSize(800, 600)
        layout = QVBoxLayout(dialog)

        editor = SourceEditor(
            project_data=self._project_data,
            source=None,
            project_folder=self._project_folder,
            parent=dialog,
        )
        layout.addWidget(editor)
        editor.set_person_filter_available(False)

        # Connect editor signals to dialog accept/reject
        editor.save_requested.connect(dialog.accept)
        editor.cancel_requested.connect(dialog.reject)

        # Strip "ArkivDigital:" prefix if present
        clean_ref = reference_text
        if clean_ref.lower().startswith("arkivdigital:"):
            clean_ref = clean_ref[len("arkivdigital:"):].strip()

        # Pre-fill reference text — this triggers _on_reference_text_changed
        # which auto-populates title, provider, structured fields via parse_reference()
        if hasattr(editor, '_ui') and hasattr(editor._ui, 'reference_text_input'):
            editor._ui.reference_text_input.setText(clean_ref)

        # Show modal
        dialog.exec()

        # Check if a source was saved
        saved_source = editor.saved_source
        if saved_source is not None:
            # Source already added to project data by SourceEditor._on_save

            # Add to combo and select it
            display = self._format_source_display(saved_source)
            self._ui.source_combo.addItem(display, saved_source.id)
            idx = self._ui.source_combo.findData(saved_source.id)
            if idx >= 0:
                self._ui.source_combo.setCurrentIndex(idx)

            self._ref_paste_input.clear()
            self._clear_status()

    # ------------------------------------------------------------------
    # Private: place management
    # ------------------------------------------------------------------

    def _on_new_place(self) -> None:
        """Open the place editor to create a new place.

        After the place is created, adds it to project data, updates the
        place combo, and selects it.
        """
        from slaktbusken.ui.editors.place_editor import PlaceEditor

        dialog = QDialog(self)
        dialog.setWindowTitle("Skapa ny plats")
        dialog.setMinimumSize(900, 750)
        layout = QVBoxLayout(dialog)

        editor = PlaceEditor(
            project_data=self._project_data,
            place=None,
            parent=dialog,
        )
        layout.addWidget(editor)

        # PlaceEditor signals
        editor.save_requested.connect(dialog.accept)
        editor.cancel_requested.connect(dialog.reject)

        dialog.exec()

        saved_place = editor.saved_place
        if saved_place is not None:
            # Place already added to project data by PlaceEditor._on_save

            # Add to combo and select it
            display = self._format_place_hierarchy(saved_place)
            self._ui.place_combo.addItem(display, saved_place.id)
            self._from_place_combo.addItem(display, saved_place.id)
            idx = self._ui.place_combo.findData(saved_place.id)
            if idx >= 0:
                self._ui.place_combo.setCurrentIndex(idx)

    # ------------------------------------------------------------------
    # Private: media management
    # ------------------------------------------------------------------

    def _add_media_item(self, media_id: str) -> None:
        """Add a media item to the list.

        Args:
            media_id: The media item ID to display.
        """
        display = media_id
        for media in self._project_data.media:
            if media.id == media_id:
                display = media.title or media.file or media.id
                break

        item = QListWidgetItem(display)
        item.setData(Qt.ItemDataRole.UserRole, media_id)
        self._ui.media_list.addItem(item)

    def _on_add_media(self) -> None:
        """Add a media link from the combo selection."""
        media_id = self._ui.media_combo.currentData()

        if not media_id:
            self._update_status("Välj ett mediaobjekt.")
            return

        # Check if already added
        for i in range(self._ui.media_list.count()):
            existing_item = self._ui.media_list.item(i)
            if existing_item and existing_item.data(Qt.ItemDataRole.UserRole) == media_id:
                self._update_status("Detta mediaobjekt är redan tillagt.")
                return

        self._add_media_item(media_id)
        self._ui.media_combo.setCurrentIndex(0)
        self._clear_status()

    def _on_remove_media(self) -> None:
        """Remove the currently selected media item."""
        current = self._ui.media_list.currentItem()
        if not current:
            self._update_status("Välj ett mediaobjekt att ta bort.")
            return

        row = self._ui.media_list.row(current)
        self._ui.media_list.takeItem(row)
        self._clear_status()

    # ------------------------------------------------------------------
    # Private: photo section management (death/funeral)
    # ------------------------------------------------------------------

    def _refresh_photo_section(self) -> None:
        """Rebuild the PhotoSectionWidget for the current event.

        Creates or replaces the PhotoSectionWidget inside the photo group box,
        connecting its buttons to appropriate handlers.
        """
        from slaktbusken.ui.widgets.photo_section_widget import PhotoSectionWidget

        # Remove existing photo section widget if present
        if self._photo_section is not None:
            self._photo_section_layout.removeWidget(self._photo_section)
            self._photo_section.setParent(None)
            self._photo_section.deleteLater()
            self._photo_section = None

        if self._photo_service is None:
            self._photo_group.setVisible(False)
            return

        # Determine the event ID (existing event or temporary placeholder)
        event_id = self._event.id if self._event else ""
        if not event_id:
            # For new events, we can't show photos yet (no ID assigned)
            self._photo_group.setVisible(False)
            return

        # Create new PhotoSectionWidget for this event
        self._photo_section = PhotoSectionWidget(
            project_data=self._project_data,
            photo_service=self._photo_service,
            entity_type="event",
            entity_id=event_id,
            parent=self._photo_group,
        )
        self._photo_section_layout.addWidget(self._photo_section)

        # Connect button signals
        self._photo_section.add_button.clicked.connect(self._on_photo_add)
        self._photo_section.photo_edited.connect(self._on_photo_edit)
        if self._photo_section.remove_button:
            self._photo_section.remove_button.clicked.connect(self._on_photo_remove)

        self._photo_group.setVisible(True)

    def _on_photo_add(self) -> None:
        """Handle 'Lägg till foto' button click in the photo section.

        Opens a file dialog filtered to image formats. On file selection,
        creates a new MediaItem with type 'photo' and a LinkedEntity
        linking it to the current event.
        """
        if self._photo_service is None:
            return

        event_id = self._event.id if self._event else None
        if not event_id:
            self._update_status("Spara händelsen först innan du lägger till foton.")
            return

        file_filter = "Bildfiler (*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.tif)"
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Välj bild",
            "",
            file_filter,
        )

        if not file_path:
            # User cancelled — do nothing
            return

        # Create the new MediaItem
        new_media = MediaItem(
            id=str(uuid.uuid4()),
            type="photo",
            file=file_path,
            title=Path(file_path).stem,
            linked_entities=[
                LinkedEntity(entity_type="event", entity_id=event_id)
            ],
        )

        # Add to project data
        self._project_data.media.append(new_media)

        # Track the photo media ID for saving
        if self._event and new_media.id not in self._event.media_ids:
            self._event.media_ids.append(new_media.id)

        # Refresh the photo section and emit signal
        if self._photo_section is not None:
            self._photo_section.refresh()
            self._photo_section.emit_photo_added(new_media.id)

        self._clear_status()

    def _on_photo_edit(self, media_item_id: str) -> None:
        """Handle 'Redigera foto' button click.

        Opens EditPhotoDialog with the selected MediaItem.

        Args:
            media_item_id: The ID of the MediaItem to edit.
        """
        if self._photo_service is None:
            return

        media_item = self._find_media_item_by_id(media_item_id)
        if media_item is None:
            return

        from slaktbusken.ui.dialogs.edit_photo_dialog import EditPhotoDialog

        dialog = EditPhotoDialog(
            media_item=media_item,
            project_data=self._project_data,
            photo_service=self._photo_service,
            parent=self,
        )
        dialog.exec()

        # Refresh photo section after dialog closes (changes may have been saved)
        if self._photo_section is not None:
            self._photo_section.refresh()

    def _on_photo_remove(self) -> None:
        """Handle 'Ta bort foto' button click.

        Removes the selected photo from the event (unlinks, does not delete
        the MediaItem from project data).
        """
        if self._photo_section is None:
            return

        photo_id = self._photo_section.get_selected_photo_id()
        if photo_id is None:
            return

        # Unlink from event via service
        if self._event and photo_id in self._event.media_ids:
            self._event_media_service.remove_media_from_event(
                self._event, photo_id
            )

        # Refresh the photo section
        self._photo_section.refresh()
        self._clear_status()

    def _find_media_item_by_id(self, media_id: str) -> Optional[MediaItem]:
        """Find a MediaItem by its ID in the project data.

        Args:
            media_id: The MediaItem ID to search for.

        Returns:
            The MediaItem if found, None otherwise.
        """
        for media_item in self._project_data.media:
            if media_item.id == media_id:
                return media_item
        return None

    # ------------------------------------------------------------------
    # Private: event media management (death/funeral)
    # ------------------------------------------------------------------

    def _on_event_media_add(self) -> None:
        """Add a new media item by opening a type selector then file dialog.

        Flow: select media type → open file dialog → prompt for title → create MediaItem.
        """
        from PySide6.QtWidgets import QInputDialog

        # Step 1: Select media type
        type_labels = [label for label, _key in NON_PHOTO_MEDIA_TYPES]
        selected_label, ok = QInputDialog.getItem(
            self,
            "Välj mediatyp",
            "Typ:",
            type_labels,
            0,
            False,
        )
        if not ok:
            return  # User cancelled

        # Find the type key
        media_type = "övrigt"
        for label, key in NON_PHOTO_MEDIA_TYPES:
            if label == selected_label:
                media_type = key
                break

        # Step 2: Open file dialog
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Välj mediafil",
            "",
            "Alla filer (*)",
        )
        if not file_path:
            return  # User cancelled

        # Step 3: Prompt for title
        title, ok = QInputDialog.getText(
            self,
            "Ange titel",
            "Titel för mediaobjektet:",
        )
        if not ok:
            return  # User cancelled

        title = title.strip()
        if not title:
            title = Path(file_path).stem

        # Create the MediaItem
        media_item = MediaItem(
            id=str(uuid.uuid4()),
            type=media_type,
            file=file_path,
            title=title,
        )

        # Add to project data
        self._project_data.media.append(media_item)

        # Track locally for linking during save
        self._event_media_items.append(media_item)

        # Display in list
        display = f"[{selected_label}] {media_item.title}"
        item = QListWidgetItem(display)
        item.setData(Qt.ItemDataRole.UserRole, media_item.id)
        self._event_media_list.addItem(item)

        self._clear_status()

    def _on_event_media_selection_changed(self, row: int) -> None:
        """Enable/disable buttons based on media list selection."""
        has_selection = row >= 0
        self._event_media_edit_button.setEnabled(has_selection)
        self._event_media_view_button.setEnabled(has_selection)
        self._event_media_remove_button.setEnabled(has_selection)

    def _on_event_media_edit(self) -> None:
        """Edit the selected media item's type and title."""
        from PySide6.QtWidgets import QInputDialog

        current = self._event_media_list.currentItem()
        if not current:
            return

        media_id = current.data(Qt.ItemDataRole.UserRole)
        media_item = self._find_media_item_by_id(media_id)
        if media_item is None:
            return

        # Step 1: Edit type
        type_labels = [label for label, _key in NON_PHOTO_MEDIA_TYPES]
        # Pre-select current type
        current_index = 0
        for i, (label, key) in enumerate(NON_PHOTO_MEDIA_TYPES):
            if key == media_item.type:
                current_index = i
                break

        selected_label, ok = QInputDialog.getItem(
            self,
            "Ändra mediatyp",
            "Typ:",
            type_labels,
            current_index,
            False,
        )
        if not ok:
            return

        # Step 2: Edit title
        new_title, ok = QInputDialog.getText(
            self,
            "Ändra titel",
            "Titel:",
            QLineEdit.EchoMode.Normal,
            media_item.title,
        )
        if not ok:
            return

        new_title = new_title.strip()
        if not new_title:
            return

        # Apply changes
        for label, key in NON_PHOTO_MEDIA_TYPES:
            if label == selected_label:
                media_item.type = key
                break
        media_item.title = new_title

        # Update list display
        current.setText(f"[{selected_label}] {new_title}")

    def _on_event_media_view(self) -> None:
        """Open/show the selected media file using the system's default application.

        For images: shows in a modal dialog.
        For all other types (video, audio, documents): opens with the OS default app.
        """
        import os
        import subprocess

        current = self._event_media_list.currentItem()
        if not current:
            return

        media_id = current.data(Qt.ItemDataRole.UserRole)
        media_item = self._find_media_item_by_id(media_id)
        if media_item is None:
            return

        from PySide6.QtWidgets import QMessageBox

        # The media reference comes from project data, which may be shared. An
        # absolute path or a ``..`` sequence stored there would resolve outside
        # the project folder, so "view this file" could display or launch an
        # arbitrary file on disk. Resolve it strictly within the project folder
        # and refuse anything that escapes it.
        if not self._project_folder:
            logger.warning(
                "Ingen projektmapp satt; kan inte öppna media säkert: %s",
                media_item.file,
            )
            QMessageBox.warning(
                self,
                "Kan inte öppna fil",
                "Mediafilen kunde inte öppnas eftersom ingen projektmapp är satt.",
            )
            return

        resolved = resolve_within(Path(self._project_folder), media_item.file)
        if resolved is None:
            logger.warning(
                "Vägrade att öppna media utanför projektmappen: %s",
                media_item.file,
            )
            QMessageBox.warning(
                self,
                "Osäker filsökväg",
                "Mediafilen kunde inte öppnas eftersom dess sökväg pekar "
                "utanför projektmappen.",
            )
            return

        file_path = resolved

        if not file_path.exists():
            QMessageBox.warning(
                self,
                "Fil saknas",
                f"Filen kunde inte hittas:\n{file_path}",
            )
            return

        # For image files, show in a dialog
        image_extensions = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".tif"}
        if file_path.suffix.lower() in image_extensions:
            from PySide6.QtGui import QPixmap
            dialog = QDialog(self)
            dialog.setWindowTitle(media_item.title)
            dialog.setModal(True)
            layout = QVBoxLayout(dialog)

            pixmap = QPixmap(str(file_path))
            if not pixmap.isNull():
                scaled = pixmap.scaled(
                    800, 600,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                image_label = QLabel()
                image_label.setPixmap(scaled)
                layout.addWidget(image_label)

            close_btn = QPushButton("Stäng")
            close_btn.clicked.connect(dialog.accept)
            layout.addWidget(close_btn)
            dialog.exec()
        else:
            # For video, audio, documents: open with the OS default handler.
            # The handler launches whatever application is registered for the
            # file's type, so a project-referenced executable/script/shortcut
            # could run code rather than open a document. Only known-safe media
            # types open directly; anything else needs explicit confirmation.
            if not is_safe_media_extension(file_path.name):
                proceed = QMessageBox.question(
                    self,
                    "Öppna okänd filtyp?",
                    "Filen är inte en känd mediatyp och kan vara ett program "
                    "eller skript som körs när den öppnas:\n\n"
                    f"{file_path.name}\n\n"
                    "Vill du öppna den ändå?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if proceed != QMessageBox.StandardButton.Yes:
                    return
            try:
                os.startfile(str(file_path))
            except AttributeError:
                # Non-Windows fallback
                subprocess.Popen(["xdg-open", str(file_path)])

    def _on_event_media_remove(self) -> None:
        """Remove the selected event media item (unlink only, preserve MediaItem)."""
        current = self._event_media_list.currentItem()
        if not current:
            self._update_status("Välj ett mediaobjekt att ta bort.")
            return

        media_id = current.data(Qt.ItemDataRole.UserRole)
        row = self._event_media_list.row(current)
        self._event_media_list.takeItem(row)

        # If editing an existing event, unlink via service
        if self._event and media_id in self._event.media_ids:
            self._event_media_service.remove_media_from_event(
                self._event, media_id
            )

        # Remove from local tracking if it was newly added
        self._event_media_items = [
            m for m in self._event_media_items if m.id != media_id
        ]

        self._clear_status()

    def _load_event_media(self) -> None:
        """Load existing non-photo event media items into the Annan media list.

        Called during _load_event to populate the non-photo media section.
        Photos are loaded separately via the PhotoSectionWidget's refresh().
        """
        if not self._event:
            return

        for media_id in self._event.media_ids:
            for media_item in self._project_data.media:
                if media_item.id == media_id and media_item.type != "photo":
                    # Find Swedish label for the type
                    type_label = media_item.type
                    for label, key in NON_PHOTO_MEDIA_TYPES:
                        if key == media_item.type:
                            type_label = label
                            break
                    display = f"[{type_label}] {media_item.title}"
                    item = QListWidgetItem(display)
                    item.setData(Qt.ItemDataRole.UserRole, media_id)
                    self._event_media_list.addItem(item)
                    break

    # ------------------------------------------------------------------
    # Private: save / cancel
    # ------------------------------------------------------------------

    def _find_matching_placement_start(
        self, candidate_end: Event
    ) -> Optional[Event]:
        """Return the Placement_Start_Event that *candidate_end* pairs to.

        An end event (``foster_home_ended`` / ``adoption_ended``) pairs to a
        start of its mapped type (``foster_home`` / ``adoption``) naming the
        SAME single child (child role) and the SAME set of parents (parent
        role), order-independent (Requirements 2A.1, 2A.5). The child/parent
        roles come from the validators' ``_PLACEMENT_START`` table so the match
        stays consistent with orphan detection.

        Returns the first matching start event in ``self._project_data.events``,
        or ``None`` when none matches (i.e. the end is an orphan).
        """
        from slaktbusken.model.validators import (
            _PLACEMENT_END,
            _PLACEMENT_START,
            _placement_pairing_key,
        )

        end_spec = _PLACEMENT_END.get(candidate_end.type)
        if end_spec is None:
            return None

        start_spec = _PLACEMENT_START[end_spec.start_type]
        end_key = _placement_pairing_key(
            candidate_end, start_spec.child_role, start_spec.parent_role
        )
        if end_key is None:
            return None

        for event in self._project_data.events:
            if event.type != end_spec.start_type:
                continue
            start_key = _placement_pairing_key(
                event, start_spec.child_role, start_spec.parent_role
            )
            if start_key is not None and start_key == end_key:
                return event
        return None

    def _build_matching_placement_start(self, candidate_end: Event) -> Event:
        """Build a dateless Placement_Start_Event pairing to *candidate_end*.

        The start is of the mapped start type (``foster_home`` for
        ``foster_home_ended``, ``adoption`` for ``adoption_ended``) and names
        the SAME child (child role) and SAME parents (parent role) as the end
        event, with no date and no place (Requirement 2A.5). A fresh uuid id is
        assigned so the new start is distinct.
        """
        from slaktbusken.model.validators import _PLACEMENT_END, _PLACEMENT_START

        end_spec = _PLACEMENT_END[candidate_end.type]
        start_spec = _PLACEMENT_START[end_spec.start_type]

        participants: list[Participant] = []
        for participant in candidate_end.participants:
            if participant.role == start_spec.child_role:
                participants.append(
                    Participant(
                        person_id=participant.person_id,
                        role=start_spec.child_role,
                    )
                )
            elif participant.role == start_spec.parent_role:
                participants.append(
                    Participant(
                        person_id=participant.person_id,
                        role=start_spec.parent_role,
                    )
                )

        return Event(
            id=str(uuid.uuid4()),
            type=end_spec.start_type,
            participants=participants,
            date=None,
            place=None,
        )

    def _offer_create_matching_placement_start(
        self, candidate_end: Event
    ) -> bool:
        """Offer to create the matching dateless start for an orphan end.

        Shows a confirmation dialog (Requirement 2A.5). On accept, builds the
        matching dateless Placement_Start_Event (same child, same parents),
        appends it to ``self._project_data.events`` so the end is no longer
        orphaned, and returns ``True`` so the caller proceeds to save the end.
        On decline, returns ``False`` and sets a status message so the caller
        can abort the save.

        The QMessageBox lives here only; the orphan detection and start-building
        logic are factored into ``_find_matching_placement_start`` and
        ``_build_matching_placement_start`` so they are testable without a modal
        dialog.
        """
        from PySide6.QtWidgets import QMessageBox

        answer = QMessageBox.question(
            self,
            "Ingen placering att avsluta",
            "Det finns ingen placering som den här händelsen avslutar.\n\n"
            "Vill du skapa en matchande placering (utan datum) med samma barn "
            "och samma föräldrar så att avslutet hör ihop med den?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )

        if answer == QMessageBox.StandardButton.Yes:
            start_event = self._build_matching_placement_start(candidate_end)
            self._project_data.events.append(start_event)
            return True

        self._update_status(
            "Avslutet har ingen matchande placering att avsluta."
        )
        return False

    def _on_save(self) -> None:
        """Validate and save the event data.

        Validates that type is selected and at least one participant exists.
        For custom event types, validates that custom_type_name is provided.
        For individual events with a subject person, the subject is added
        automatically. For family events, at least two participants are
        expected (validated with a warning but not enforced).
        On success, stores the result in saved_event.
        """
        # Validate: type required
        event_type = self._ui.type_combo.currentData()
        if not event_type:
            self._update_status("Välj en händelsetyp.")
            return

        # Validate: custom type name required for custom events
        custom_type_name: Optional[str] = None
        if event_type in CUSTOM_EVENT_TYPES:
            custom_type_name = self._ui.custom_type_input.text().strip()
            if not custom_type_name:
                self._update_status("Ange ett eget typnamn för anpassad händelsetyp.")
                return

        # Cause of death (only for death events)
        cause_of_death: Optional[str] = None
        if event_type == "death":
            cause_text = self._ui.cause_of_death_input.text().strip()
            if cause_text:
                cause_of_death = cause_text

        # Collect participants
        participants: list[Participant] = []
        is_family_event = event_type in FAMILY_EVENT_TYPES

        is_placement_event = event_type in PLACEMENT_PARENT_ROLES

        if (
            self._subject_person_id
            and not self._event
            and not is_family_event
            and not is_placement_event
        ):
            # Individual event from person editor: subject is the sole participant
            role = EVENT_TYPE_ROLES.get(event_type, "huvudperson")
            participants.append(
                Participant(person_id=self._subject_person_id, role=role)
            )
        else:
            # Collect from table (family + placement events, editing existing,
            # standalone)
            table = self._ui.participants_table
            for row in range(table.rowCount()):
                person_id = table.item(row, 0).data(Qt.ItemDataRole.UserRole)
                role = table.item(row, 1).text()
                participants.append(Participant(person_id=person_id, role=role))

        # Validate: at least one participant
        if not participants:
            self._update_status("Minst en deltagare krävs.")
            return

        # Date (a changed date must be real in the chosen calendar)
        form_date = self._current_date_form()
        loaded_date = DateFormState.from_date(
            self._event.date if self._event is not None else None
        )
        if not form_date.same_as(loaded_date):
            date_errors = validate_date_form(form_date)
            if date_errors:
                self._update_status(" ".join(date_errors))
                return

        # Place and from-place
        place_id = self._ui.place_combo.currentData() or None
        from_place_id = self._from_place_combo.currentData() or None

        # Media IDs
        media_ids: list[str] = []
        for i in range(self._ui.media_list.count()):
            item = self._ui.media_list.item(i)
            if item:
                media_id = item.data(Qt.ItemDataRole.UserRole)
                if media_id:
                    media_ids.append(media_id)

        # Collect event media IDs from the event media list (non-photo)
        event_media_ids: list[str] = []
        for i in range(self._event_media_list.count()):
            item = self._event_media_list.item(i)
            if item:
                    media_id = item.data(Qt.ItemDataRole.UserRole)
                    if media_id:
                        event_media_ids.append(media_id)

        # Collect photo IDs from the photo section
        photo_media_ids: list[str] = []
        if self._photo_section is not None:
            for i in range(self._photo_section.photo_list.count()):
                if i < len(self._photo_section._photo_ids):
                    photo_media_ids.append(self._photo_section._photo_ids[i])

        # Merge regular media_ids with event media_ids and photo_ids
        all_media_ids = media_ids + event_media_ids + photo_media_ids

        form = EventFormState(
            type=event_type,
            custom_type_name=custom_type_name,
            cause_of_death=cause_of_death,
            notes=self._event_notes_edit.toPlainText().strip(),
            date=form_date,
            place_id=place_id,
            from_place_id=from_place_id,
            citation_rows=self._collect_citation_rows(),
            participants=participants,
            media_ids=all_media_ids,
        )

        # Ask every needed question first; nothing changes until all are
        # answered, and "Avbryt" in any of them aborts the whole save.
        choices: dict[CitationContext, CitationChoice] = {}
        for need in prompts_needed(self._event, form):
            choice = self._ask_citation_choice(need)
            if choice == CitationChoice.CANCEL:
                return
            choices[need.context] = choice

        try:
            assembled = assemble_event(self._event, form, choices)
        except ValueError as exc:
            self._update_status(str(exc))
            return
        event_id = assembled.id
        self._saved_event = assembled

        # One-click fix for an orphan placement end event (Requirement 2A.5).
        # When saving a Placement_End_Event that pairs to no existing
        # Placement_Start_Event, offer to create a dateless matching start (same
        # child, same parents) in this same save step rather than only rejecting
        # the end. On accept, the start is created so the end is no longer
        # orphaned; on decline, the save is aborted so the user can correct it.
        if event_type in PLACEMENT_END_TO_START:
            if self._find_matching_placement_start(self._saved_event) is None:
                if not self._offer_create_matching_placement_start(
                    self._saved_event
                ):
                    # User declined — abort the save, leaving the editor open.
                    self._saved_event = None
                    return

        # Link newly added event media items via EventMediaService
        for media_item in self._event_media_items:
            if media_item.id in event_media_ids:
                self._event_media_service.add_media_to_event(
                    self._saved_event, media_item
                )

        self._clear_status()
        logger.info("Händelse sparad: %s", event_id)
        self.save_requested.emit()
        self.close()

    def _on_cancel(self) -> None:
        """Close the editor without saving."""
        self._saved_event = None
        self.cancel_requested.emit()
        self.close()

    # ------------------------------------------------------------------
    # Private: helpers
    # ------------------------------------------------------------------

    def _collect_source_refs(self) -> list[SourceRef]:
        """Collect source references from the sources table.

        Returns:
            List of SourceRef objects from the table rows, including aspects.
        """
        source_refs: list[SourceRef] = []
        table = self._ui.sources_table
        for row in range(table.rowCount()):
            source_id = table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            quality = table.item(row, 1).data(Qt.ItemDataRole.UserRole)
            note = self._row_note(row)
            aspects = table.item(row, 0).data(Qt.ItemDataRole.UserRole + 1) or []
            source_refs.append(
                SourceRef(source_id=source_id, quality=quality, note=note, aspects=aspects)
            )
        return source_refs

    def _collect_citation_rows(self) -> list[CitationRow]:
        """Rows of the Källor table with the context chosen in "Gäller"."""
        refs = self._collect_source_refs()
        return [
            CitationRow(context=self._row_context(row), ref=ref)
            for row, ref in enumerate(refs)
        ]

    def _current_date_form(self) -> DateFormState:
        """The date fields as the form shows them.

        An unparsed date loaded from the file stays as loaded while the date
        field is empty; typing a date replaces it.
        """
        text = self._ui.date_value_input.text().strip()
        if self._loaded_unparsed and not text and self._event is not None:
            return DateFormState.from_date(self._event.date)
        qualifier = self._date_qualifier_combo.currentData() or "exact"
        value_to = None
        if qualifier in _RANGE_QUALIFIER_KEYS:
            value_to = self._date_to_input.text().strip() or None
        return DateFormState(
            text=text,
            qualifier=qualifier,
            value_to=value_to,
            calendar=self._date_calendar_combo.currentData() or "gregorian",
        )

    def _build_citation_prompt(
        self, need: PromptNeed
    ) -> tuple[QMessageBox, dict[QPushButton, CitationChoice]]:
        """Build the question for ``need`` with Swedish texts.

        "Flytta till händelsen" is the default button; "Avbryt" is also what
        Esc and the window close button answer.
        """
        message, informative = prompt_text_sv(need)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Källhänvisningar")
        box.setText(message)
        if informative:
            box.setInformativeText(informative)
        buttons: dict[QPushButton, CitationChoice] = {}
        for choice in need.allowed:
            role = (
                QMessageBox.ButtonRole.RejectRole
                if choice == CitationChoice.CANCEL
                else QMessageBox.ButtonRole.ActionRole
            )
            button = box.addButton(CHOICE_LABELS_SV[choice], role)
            buttons[button] = choice
            if choice == DEFAULT_CHOICE:
                box.setDefaultButton(button)
            if choice == CitationChoice.CANCEL:
                box.setEscapeButton(button)
        return box, buttons

    def _ask_citation_choice(self, need: PromptNeed) -> CitationChoice:
        """Show the prompt for ``need`` and return the answer."""
        box, buttons = self._build_citation_prompt(need)
        box.exec()
        return buttons.get(box.clickedButton(), CitationChoice.CANCEL)

    def _get_person_display(
        self, person_id: str, index: "_LifeYearIndex | None" = None
    ) -> str:
        """Get a human-readable display string for a person.

        Args:
            person_id: The person ID to look up.
            index: A prebuilt lookup for many calls in a row; without one the
                person and their life years are looked up directly.

        Returns:
            A display string with the person's name or ID.
        """
        person = (
            index.person(person_id)
            if index is not None
            else next((p for p in self._project_data.persons if p.id == person_id), None)
        )
        if person is None:
            return person_id
        if person.names:
            name = person.names[0]
            parts = []
            if name.given:
                parts.append(name.given)
            if name.surname:
                parts.append(name.surname)
            if parts:
                return " ".join(parts) + self._life_year_suffix(person_id, index)
        return person_id

    def _life_year_suffix(
        self, person_id: str, index: "_LifeYearIndex | None" = None
    ) -> str:
        """Build the " (birth–death)" life-years suffix for a person.

        Derives the birth and death year from the four-digit year portion of
        the person's birth/death event ``date.value`` (looked up the same way
        the Ansedel report does). Degrades gracefully:

        - both years known  -> " (1914–1978)"
        - birth year only    -> " (1914–)"
        - death year only    -> " (–1978)"
        - neither known      -> "" (no parentheses)

        The separator is the EN DASH (U+2013), matching the project's date-range
        formatting in ``swedish_locale.py``.

        Args:
            person_id: The person ID to build the suffix for.
            index: A prebuilt lookup, as for :meth:`_get_person_display`.

        Returns:
            The parenthesised life-years suffix, or an empty string when neither
            year is known.
        """
        if index is not None:
            birth_year = index.year(person_id, "birth")
            death_year = index.year(person_id, "death")
        else:
            birth_year = self._person_event_year(person_id, "birth")
            death_year = self._person_event_year(person_id, "death")

        if not birth_year and not death_year:
            return ""
        return f" ({birth_year}\u2013{death_year})"

    def _person_event_year(self, person_id: str, event_type: str) -> str:
        """Return the four-digit year of a person's event, or "" if unknown.

        Scans the project events for an event of ``event_type`` that has the
        person as a participant (same lookup as ``reports/ansedel.py``), then
        takes the first four characters of ``date.value`` as the year. Values
        shorter than four characters or whose first four characters are not all
        digits are treated as unknown rather than raising.

        Args:
            person_id: The person whose event year is wanted.
            event_type: The event type to look up (e.g. "birth" or "death").

        Returns:
            The four-digit year string, or "" when the event or a usable year
            is missing.
        """
        for event in self._project_data.events:
            if event.type != event_type:
                continue
            if not any(p.person_id == person_id for p in event.participants):
                continue
            # Only exact (and legacy "about") dates give a plain year; before,
            # after, ranges, estimates and unparsed dates never do.
            return display_year(event.date) or ""
        return ""

    def _get_source_display(self, source_id: str) -> str:
        """Get a human-readable display string for a source.

        Args:
            source_id: The source ID to look up.

        Returns:
            A display string with the source title and reference text.
        """
        for source in self._project_data.sources:
            if source.id == source_id:
                return self._format_source_display(source)
        return source_id

    @staticmethod
    def _format_source_display(source: Source) -> str:
        """Format a source for display in combo boxes and tables.

        Shows title combined with reference_text to distinguish sources
        that share the same title. If no title, falls back to reference_text.

        Args:
            source: The source to format.

        Returns:
            A formatted display string.
        """
        title = source.title or ""
        ref = source.reference_text or ""

        if title and ref:
            return f"{title} — {ref}"
        if title:
            return title
        if ref:
            return ref
        return source.id

    def _format_place_hierarchy(self, place) -> str:
        """Format a place with its full hierarchy path.

        Walks up parent_place_id to build a comma-separated string from
        most specific to least specific (e.g. "Ljusdals kyrka, Ljusdal,
        Gävleborgs län, Sverige").

        Args:
            place: The Place to format.

        Returns:
            Full hierarchy string.
        """
        parts = [place.name]
        current = place
        visited: set[str] = {current.id}
        while current.parent_place_id:
            parent = None
            for p in self._project_data.places:
                if p.id == current.parent_place_id:
                    parent = p
                    break
            if parent is None or parent.id in visited:
                break
            parts.append(parent.name)
            visited.add(parent.id)
            current = parent
        return ", ".join(parts)

    def _update_status(self, message: str) -> None:
        """Update the status label text with an error/info message.

        Args:
            message: The status message to display.
        """
        self._ui.status_label.setText(message)

    def _clear_status(self) -> None:
        """Clear the status label."""
        self._ui.status_label.setText("")
