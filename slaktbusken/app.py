"""Application shell — thin wiring layer between services and UI.

Instantiates all services, creates the main window, and forwards
UI events (menu actions) to the appropriate service methods.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QVBoxLayout

from slaktbusken.relationship.calculator import RelationshipCalculator
from slaktbusken.services.commit.translation_commit import (
    ImportSaveUnfinished,
    SaveConflict,
    SaveFailed,
)
from slaktbusken.services.delete_service import DeleteService
from slaktbusken.gedcom.errors import ImportAborted
from slaktbusken.services.edit_session import MSG_IMPORT_SAVE_UNFINISHED
from slaktbusken.services.export_service import ExportService
from slaktbusken.services.import_service import ImportError as ImportServiceError
from slaktbusken.services.import_service import ImportService
from slaktbusken.services.project_service import MergeInProgressError, ProjectService
from slaktbusken.services.report_service import ReportService
from slaktbusken.services.translation_service import TranslationService
from slaktbusken.services.validation_service import ValidationService
from slaktbusken.ui.dialogs.delete_person_dialog import DeletePersonDialog
from slaktbusken.ui.main_window import MainWindow

logger = logging.getLogger(__name__)


# Maps the context-menu override action types to the parentage value written
# into ProjectData.connection_overrides. "override_clear" removes the key.
_OVERRIDE_ACTION_VALUES: dict[str, str] = {
    "override_biological": "biological",
    "override_foster": "foster",
    "override_adoptive": "adoptive",
}


def apply_connection_override(
    overrides: dict[str, str], action_type: str, person_id: str
) -> bool:
    """Write or clear a child's parentage override in the overrides dict.

    Pure dict mutation, factored out of the GUI handler so it can be unit
    tested without a Qt application. For the three set actions the child's
    entry is set to ``biological``/``foster``/``adoptive``; for
    ``override_clear`` the entry is removed if present
    (Requirements 5.1, 5.4, 5.5).

    Args:
        overrides: The ``ProjectData.connection_overrides`` dict to mutate.
        action_type: One of ``override_biological``, ``override_foster``,
            ``override_adoptive``, or ``override_clear``.
        person_id: The child whose override is being set or cleared.

    Returns:
        ``True`` if the dict was changed, ``False`` otherwise (e.g. clearing a
        child that had no override, or setting the value it already holds).
    """
    if action_type == "override_clear":
        return overrides.pop(person_id, None) is not None

    value = _OVERRIDE_ACTION_VALUES.get(action_type)
    if value is None:
        return False
    if overrides.get(person_id) == value:
        return False
    overrides[person_id] = value
    return True


MSG_ADD_RELATIVE_FAMILY_MISSING = "Familjen {family_id} finns inte längre."
MSG_ADD_RELATIVE_NO_TARGET = "Ingen person är vald att knyta den nya personen till."
MSG_IMPORT_NO_PROJECT = "Öppna eller skapa ett projekt innan du importerar."


def find_add_relative_problem(
    families, role: str, family_id: str, active_id: str
) -> str | None:
    """Return why a new relative cannot be linked, or ``None`` when it can.

    Pure check run before the person editor opens, so that a new person is
    never saved without a link to anyone.

    Args:
        families: The project's families (objects with an ``id``).
        role: ``father``, ``mother``, ``child`` or ``partner``.
        family_id: The family to join, or an empty string.
        active_id: The person the relative is added to, or an empty string.

    Returns:
        A Swedish message, or ``None`` if linking is possible.
    """
    if family_id and not any(f.id == family_id for f in families):
        return MSG_ADD_RELATIVE_FAMILY_MISSING.format(family_id=family_id)
    if not family_id and not active_id and role in ("child", "partner"):
        return MSG_ADD_RELATIVE_NO_TARGET
    return None


MSG_SESSION_ACTION_REFUSED = (
    'Spara eller avbryt redigeringen i "{title}" innan du {action}.'
)


def _refuse_during_edit_session(project_service, parent, action: str) -> bool:
    """Show the Requirement 1.8 refusal when an edit session is active.

    Returns:
        True when the action must not proceed.
    """
    session = project_service.active_edit_session
    if session is None:
        return False
    QMessageBox.warning(
        parent,
        "Redigering pågår",
        MSG_SESSION_ACTION_REFUSED.format(title=session.owner_title, action=action),
    )
    return True


def _begin_person_session(project_service, parent):
    """Start the Edit_Session of a person editor, or show why it cannot.

    Returns:
        The session, or ``None`` after showing the Swedish refusal message
        (the person editor then does not open).
    """
    from slaktbusken.services.edit_session import (
        EditSessionBusy,
        EditSessionRefused,
        UnsavedEditorsBlock,
    )

    try:
        return project_service.begin_edit_session("Personredigerare")
    except (UnsavedEditorsBlock, EditSessionBusy, EditSessionRefused) as exc:
        QMessageBox.warning(parent, "Kan inte öppna personredigeraren", str(exc))
        return None


def _rollback_session_quietly(session) -> None:
    """Roll back after an error or an editor result without data.

    If rollback is refused because the project changed outside the session, the
    changes are kept (committed) rather than lost.
    """
    from slaktbusken.services.edit_session import EditSessionConflict

    if session is None or session._closed:
        return
    try:
        session.rollback()
    except EditSessionConflict:
        session.commit()

def _construct_editor_in_session(session, factory, **kwargs):
    """Build a PersonEditor; roll the session back if construction raises."""
    try:
        return factory(**kwargs)
    except BaseException:
        _rollback_session_quietly(session)
        raise


class _SessionDialog(QDialog):
    """Dialog around a PersonEditor that owns an Edit_Session.

    Every way of leaving without saving (Avbryt, Esc, the close button) ends in
    ``reject``, which rolls the session back. If the project changed outside
    the session the rollback is refused and the user chooses between "Spara"
    and "Behåll redigeraren öppen" (Requirement 1.11).
    """

    def __init__(self, parent, session) -> None:
        super().__init__(parent)
        self._session = session
        self._editor = None

    def attach_editor(self, editor) -> None:
        """Remember the person editor used by the "Spara" choice."""
        self._editor = editor

    def reject(self) -> None:  # noqa: D401 - Qt override
        """Roll the session back, then close; keep the dialog on a conflict."""
        from slaktbusken.services.edit_session import EditSessionConflict

        session = self._session
        if session is not None and not session._closed:
            try:
                session.rollback()
            except EditSessionConflict as exc:
                if self._ask_conflict(str(exc)) == "save" and self._editor is not None:
                    self._editor._on_save()  # accepts the dialog when valid
                return
        super().reject()

    def _ask_conflict(self, text: str) -> str:
        """Ask "Spara" or "Behåll redigeraren öppen"; returns 'save' or 'keep'."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Kan inte avbryta")
        box.setText(
            "Projektet har ändrats utanför redigeringen. Avbrytning kan inte "
            "ångra ändringarna säkert. Spara eller håll redigeraren öppen."
        )
        save_btn = box.addButton("Spara", QMessageBox.ButtonRole.AcceptRole)
        keep_btn = box.addButton(
            "Behåll redigeraren öppen", QMessageBox.ButtonRole.RejectRole
        )
        box.setDefaultButton(keep_btn)
        box.exec()
        return "save" if box.clickedButton() is save_btn else "keep"


def _write_abort_log(aborted: ImportAborted, gedcom_path: Path, project_folder: Path) -> Path | None:
    """Write an aborted import to the project's log folder.

    The message box shows only the first findings, so the full list (and the
    traceback of an unexpected error) goes to ``<project>/log``, next to the
    normal import log. Returns the file, or None if it could not be written;
    a missing diagnostic file never hides the abort itself.
    """
    from datetime import datetime

    try:
        log_dir = project_folder / "log"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / f"import-avbruten-{datetime.now():%Y%m%d-%H%M%S}.log"
        lines = [
            f"GEDCOM Import Log — {datetime.now():%Y-%m-%d %H:%M:%S}",
            f"Fil: {gedcom_path.name}",
            "",
            "IMPORTEN AVBRÖTS. Ingenting har ändrats i projektet.",
            f"Fas: {aborted.phase or 'okänd'}",
            "",
            aborted.message_sv,
            "",
            "== Detaljer ==",
            aborted.traceback_text or "(inga)",
            "",
        ]
        log_file.write_text("\n".join(lines), encoding="utf-8")
        return log_file
    except Exception as exc:  # noqa: BLE001
        logger.warning("Kunde inte skriva avbrottslogg: %s", exc)
        return None


class Application:
    """Application shell that wires services to the UI.

    Creates all service instances, instantiates the main window, and
    provides callback methods invoked by menu/toolbar actions. Acts as
    the single coordination point between the UI layer and business logic.
    """

    def __init__(self) -> None:
        """Initialise services and create the main window."""
        # Core services
        self.project_service = ProjectService()
        self.validation_service = ValidationService()
        self.report_service = ReportService()
        self.import_service = ImportService(
            self.validation_service, self.report_service
        )
        self.export_service = ExportService(self.report_service)
        self.translation_service = TranslationService()
        self.delete_service = DeleteService(self.project_service)

        # Research change notification: services call
        # project_service.notify_research_changed(); that is bridged to a Qt
        # signal so open views can connect their refresh slots to it.
        from slaktbusken.ui.research_signals import ResearchSignals

        self._research_signals = ResearchSignals()
        self.project_service.add_research_listener(self._research_signals.changed.emit)

        # Entity editors reach the research actions through this gateway.
        from slaktbusken.ui.research_gateway import set_research_gateway

        set_research_gateway(self)

        # Merge: one editor registry owned here, and this object is the
        # gateway through which merge widgets reach the application.
        self._register_merge_gateway()

        # Application-level settings service
        from slaktbusken.persistence.app_settings_io import AppSettingsService

        self.app_settings_service = AppSettingsService()
        self.app_settings_service.load()

        # Main window (receives self for action callbacks)
        self.main_window = MainWindow(self)

        # Populate recent projects submenu
        self._refresh_recent_projects_menu()

        # Connect person list selection to diagram panel navigation
        self.main_window.person_list_panel.person_selected.connect(
            self.main_window.diagram_panel.set_active_person
        )

        # Connect person list selection to detail panel
        self.main_window.person_list_panel.person_selected.connect(
            self.main_window._on_person_activated_for_detail
        )

        # Connect person count changes to status bar
        self.main_window.person_list_panel.person_count_changed.connect(
            self.main_window.update_person_count
        )

        # Connect double-click signals to open person editor
        self.main_window.person_list_panel.person_edit_requested.connect(
            self.open_person_editor
        )
        self.main_window.diagram_panel.person_double_clicked.connect(
            self.open_person_editor
        )

        # Connect placeholder click to add new person
        self.main_window.diagram_panel.placeholder_clicked.connect(
            self.handle_placeholder_click
        )

        # Connect context menu actions from diagram panel
        self.main_window.diagram_panel.context_menu_action.connect(
            self.handle_context_menu_action
        )

        # Connect context menu actions from person list panel
        self.main_window.person_list_panel.context_menu_action.connect(
            self.handle_context_menu_action
        )

        # Merge entry points: panels carry the ordered ids; the gateway
        # (this object) opens the comparison or the candidate editor.
        for panel in (
            self.main_window.diagram_panel,
            self.main_window.person_list_panel,
        ):
            panel.compare_requested.connect(self._on_compare_requested)
            panel.mark_candidates_requested.connect(
                self._on_mark_candidates_requested
            )

        # Connect diagram single-click selection to detail panel
        self.main_window.diagram_panel.person_selected.connect(
            self.main_window._on_person_activated_for_detail
        )

        # Refresh the person list and the diagram after research changes
        self._research_signals.changed.connect(self._on_research_changed)

        # Apply saved theme
        self._apply_theme(self.app_settings_service._settings.theme)

        # Apply saved magnifying glass settings
        startup_settings = self.app_settings_service._settings
        self.main_window.diagram_panel.set_magnifier_settings(
            startup_settings.magnifier_zoom, startup_settings.magnifier_size
        )

        # Remember window sizes and positions (all windows, app-wide).
        self._install_window_geometry_keeper()

        # Auto-open default project if configured
        self._auto_open_default_project()

    # ------------------------------------------------------------------
    # Window geometry
    # ------------------------------------------------------------------

    def _install_window_geometry_keeper(self) -> None:
        """Restore and record the size and position of every window.

        Geometries are kept in the application settings (per computer, never in
        a project) and written when the application quits.
        """
        from PySide6.QtWidgets import QApplication as _QApp

        from slaktbusken.ui.window_geometry import (
            KEY_PROPERTY,
            MAIN_WINDOW_KEY,
            TRACK_PROPERTY,
            WindowGeometryKeeper,
        )

        qt_app = _QApp.instance()
        if qt_app is None:
            return
        self._geometry_keeper = WindowGeometryKeeper(
            lambda: self.app_settings_service._settings.window_geometries
        )
        qt_app.installEventFilter(self._geometry_keeper)

        self.main_window.setProperty(TRACK_PROPERTY, True)
        self.main_window.setProperty(KEY_PROPERTY, MAIN_WINDOW_KEY)
        qt_app.aboutToQuit.connect(self._save_window_geometries)

    def _save_window_geometries(self) -> None:
        """Write window geometries and person list column widths to the settings file."""
        keeper = getattr(self, "_geometry_keeper", None)
        if keeper is None:
            return
        # The main window may still be visible when quitting starts.
        if self.main_window.isVisible():
            keeper.remember(self.main_window)
        self.main_window.person_list_panel.save_column_widths()
        self.app_settings_service.save(self.app_settings_service._settings)

    # ------------------------------------------------------------------
    # Research change notification
    # ------------------------------------------------------------------

    @property
    def research_changed(self):
        """Signal emitted after research data changes.

        Connect a ``QObject`` method to it to refresh a view that shows
        research-derived content; the connection is dropped automatically when
        that object is destroyed.
        """
        return self._research_signals.changed

    def _on_research_changed(self) -> None:
        """Refresh the always-open views after research data changed.

        Rebuilds the person list and re-renders the diagram, preserving the
        active person, the same way saving a person does. Does nothing when no
        project is open.
        """
        if self.project_service.project_path is None:
            return

        self._update_status()
        self.main_window.person_list_panel.refresh()
        self.main_window.detail_panel.refresh()
        panel = self.main_window.diagram_panel
        panel.set_project_data(self.project_service.data)
        panel.set_person_box_config(self.app_settings_service._settings.person_box_config)

    # ------------------------------------------------------------------
    # Action callbacks (invoked by MainWindow actions)
    # ------------------------------------------------------------------

    def _resolve_person_request(self, person_id: str) -> str | None:
        """Map a requested person id to the person to open (Requirement 36.14).

        A retired id gives its survivor and a status-bar message; an id that
        resolves to nobody gives a message naming the id and returns None.
        """
        from slaktbusken.services.person_lookup import resolve_person_request

        if not person_id:
            return None
        result = resolve_person_request(self.project_service.data, person_id)
        if result.person_id is None:
            QMessageBox.information(
                self.main_window,
                "Personen hittades inte",
                f"Personen {person_id} finns inte och kunde inte öppnas.",
            )
            return None
        if result.redirected_from is not None:
            survivor = next(
                (p for p in self.project_service.data.persons if p.id == result.person_id),
                None,
            )
            name = ""
            if survivor is not None and survivor.names:
                n = survivor.names[0]
                name = f"{n.given} {n.surname}".strip()
            name = name or result.person_id
            self.main_window.statusBar().showMessage(
                f"Personen {result.redirected_from} slogs samman med {name}.", 8000
            )
        return result.person_id

    def show_person(self, person_id: str) -> None:
        """Select the person in the person list and open the person editor."""
        if self.project_service.project_path is None:
            return
        resolved = self._resolve_person_request(person_id)
        if resolved is None:
            return
        try:
            self.main_window.person_list_panel.select_person_from_diagram(resolved)
        except Exception:  # noqa: BLE001 - selection is best effort
            logger.exception("Personen kunde inte markeras i listan.")
        self.open_person_editor(resolved)

    def open_person_editor(self, person_id: str) -> None:
        """Open the person editor dialog for the given person.

        Finds the person by ID, creates a PersonEditor wrapped in a
        QDialog, and shows it modally. On save, updates project data
        and refreshes the UI.

        Args:
            person_id: The ID of the person to edit.
        """
        from slaktbusken.ui.editors.person_editor import PersonEditor

        resolved = self._resolve_person_request(person_id)
        if resolved is None:
            return
        person_id = resolved

        # Find the person
        person = None
        for p in self.project_service.data.persons:
            if p.id == person_id:
                person = p
                break

        if person is None:
            logger.warning("Person med ID '%s' hittades inte.", person_id)
            return

        session = _begin_person_session(self.project_service, self.main_window)
        if session is None:
            return

        # Create dialog wrapper
        dialog = _SessionDialog(self.main_window, session)
        # Build display name for the title
        if person.names:
            first_name = person.names[0]
            person_display = f"{first_name.given} {first_name.surname}".strip()
        else:
            person_display = person.id
        dialog.setWindowTitle(f"Redigera Person - {person_display}")
        dialog.setMinimumSize(600, 700)
        dialog.resize(700, 850)
        layout = QVBoxLayout(dialog)

        # Create editor widget
        editor = _construct_editor_in_session(
            session,
            PersonEditor,
            project_data=self.project_service.data,
            person=person,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
            project_folder=self.project_service.project_path.parent if self.project_service.project_path else None,
            project_service=self.project_service,
        )
        session.owner_title = editor.editor_title
        dialog.attach_editor(editor)
        layout.addWidget(editor)

        # Connect editor signals to dialog accept/reject
        editor.save_requested.connect(dialog.accept)
        editor.cancel_requested.connect(dialog.reject)

        # Show modal dialog
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        except BaseException:
            _rollback_session_quietly(session)
            raise
        if not accepted:
            _rollback_session_quietly(session)  # no-op after reject()
            return
        saved = editor.saved_person
        if saved is None:
            _rollback_session_quietly(session)
            return
        self.main_window.show_progress("Uppdaterar...")
        QApplication.processEvents()
        try:
            try:
                # Replace the person in project data. An unchanged person keeps
                # its identity so that saving without edits changes nothing.
                persons = self.project_service.data.persons
                for i, existing in enumerate(persons):
                    if existing.id == saved.id:
                        if existing != saved:
                            persons[i] = saved
                        break
            except BaseException:
                _rollback_session_quietly(session)
                raise
            # The commit marks the project changed once, if anything changed.
            session.commit()
            self._update_status()

            # Refresh person list and re-render diagram preserving active person
            self.main_window.person_list_panel.refresh()
            panel = self.main_window.diagram_panel
            panel.set_project_folder(self.project_service.project_path.parent if self.project_service.project_path else None)
            panel.set_project_data(self.project_service.data)
            panel.set_person_box_config(self.app_settings_service._settings.person_box_config)
        finally:
            self.main_window.hide_progress()

    def add_standalone_person(self) -> None:
        """Create a new person with no family affiliations.

        Opens the person editor for a new person. On save, adds the person
        to project data and sets them as the active person in the diagram.
        """
        from slaktbusken.model.person import Person, Name
        from slaktbusken.services.id_registry import issue_person_id
        from slaktbusken.ui.editors.person_editor import PersonEditor

        if self.project_service.data is None:
            return

        # Collect existing IDs for generator
        data = self.project_service.data
        existing_ids: set[str] = set()
        for p in data.persons:
            existing_ids.add(p.id)
        for f in data.families:
            existing_ids.add(f.id)
        for e in data.events:
            existing_ids.add(e.id)
        for pl in data.places:
            existing_ids.add(pl.id)
        for s in data.sources:
            existing_ids.add(s.id)

        new_id = issue_person_id(data, existing_ids)

        new_person = Person(
            id=new_id,
            sex="U",
            names=[Name(type="birth", given="", surname="")],
        )

        session = _begin_person_session(self.project_service, self.main_window)
        if session is None:
            return

        # Open editor
        dialog = _SessionDialog(self.main_window, session)
        dialog.setWindowTitle("Lägg till person")
        dialog.setMinimumSize(600, 700)
        layout = QVBoxLayout(dialog)

        editor = _construct_editor_in_session(
            session,
            PersonEditor,
            project_data=data,
            person=new_person,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
            project_folder=self.project_service.project_path.parent if self.project_service.project_path else None,
            project_service=self.project_service,
        )
        session.owner_title = editor.editor_title
        dialog.attach_editor(editor)
        layout.addWidget(editor)
        editor.save_requested.connect(dialog.accept)
        editor.cancel_requested.connect(dialog.reject)

        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        except BaseException:
            _rollback_session_quietly(session)
            raise
        saved = editor.saved_person
        if not accepted or saved is None:
            _rollback_session_quietly(session)  # no-op after reject()
            return

        self.main_window.show_progress("Uppdaterar...")
        QApplication.processEvents()
        try:
            try:
                # Add person to project (no family affiliations)
                data.persons.append(saved)
            except BaseException:
                _rollback_session_quietly(session)
                raise

            # The commit marks the project changed once.
            session.commit()
            self._update_status()
            self.main_window.person_list_panel.refresh()

            # Set the new person as active
            panel = self.main_window.diagram_panel
            panel.set_project_folder(self.project_service.project_path.parent if self.project_service.project_path else None)
            panel.set_project_data(data)
            panel.set_person_box_config(self.app_settings_service._settings.person_box_config)
            panel.set_active_person(saved.id)
        finally:
            self.main_window.hide_progress()

    def handle_context_menu_action(self, action_type: str, person_id: str) -> None:
        """Route context menu actions to the appropriate handler.

        Dispatches actions triggered from the DiagramPanel or
        PersonListPanel context menus.

        Args:
            action_type: The action identifier (e.g. 'make_active',
                'edit_person', 'new_partner', etc.).
            person_id: The ID of the person the action applies to.
        """
        if action_type == "make_active":
            self.main_window.diagram_panel.set_active_person(person_id)
        elif action_type == "edit_person":
            self.open_person_editor(person_id)
        elif action_type == "new_partner":
            self._handle_context_add_relative("partner", person_id)
        elif action_type == "new_father":
            self._handle_context_add_relative("father", person_id)
        elif action_type == "new_mother":
            self._handle_context_add_relative("mother", person_id)
        elif action_type == "new_child":
            self._handle_context_add_relative("child", person_id)
        elif action_type == "show_relationship":
            self._show_relationship_for_person(person_id)
        elif action_type == "delete_person":
            self._handle_delete_person(person_id)
        elif action_type == "filter_dna_matches":
            self._handle_filter_dna_matches(person_id)
        elif action_type == "show_on_map":
            self.show_person_map(person_id)
        elif action_type in (
            "override_biological",
            "override_foster",
            "override_adoptive",
            "override_clear",
        ):
            self._handle_connection_override(action_type, person_id)
        else:
            logger.warning("Unknown context menu action: %s", action_type)

    def _handle_connection_override(self, action_type: str, person_id: str) -> None:
        """Set or clear a child's per-connection parentage override.

        Writes/clears ``ProjectData.connection_overrides[person_id]`` and
        redraws the active diagram so the override takes visual effect
        immediately (Requirements 5.1, 5.4, 5.5). The resolver
        (``resolve_parent_display``) already consumes the dict, so writing it
        plus a redraw is sufficient; the serializer persists the dict on save.

        Args:
            action_type: One of ``override_biological``, ``override_foster``,
                ``override_adoptive``, or ``override_clear``.
            person_id: The child whose parent connection is being overridden.
        """
        data = self.project_service.data
        changed = apply_connection_override(
            data.connection_overrides, action_type, person_id
        )
        if not changed:
            return

        # Mirror how the service marks direct data mutations dirty so the
        # override is persisted on the next save (Requirement 5.5).
        self.project_service.mark_changed()
        self._update_status()

        # Lightest redraw: the panel re-renders from the same ProjectData
        # object the views read connection_overrides from.
        self.main_window.diagram_panel._refresh_diagram()

    def _handle_context_add_relative(self, role: str, person_id: str) -> None:
        """Handle adding a relative via context menu.

        Directly calls handle_placeholder_click with an explicit target
        person ID, avoiding fragile active-person swapping.

        For the ``child`` role, if the clicked person has one or more partner
        families, first show a chooser letting the user pick which partner
        family the child belongs to (i.e. who the other parent is), or create
        a new single-parent family. Choosing an existing family routes through
        the regular ``family_id`` path so the child is added exactly like the
        in-graph "Lägg till barn" flow (ParentChildLink from every partner).

        Args:
            role: The relationship role ('partner', 'father', 'mother', 'child').
            person_id: The ID of the person to add the relative to.
        """
        if role == "child":
            self._handle_context_add_child(person_id)
            return

        # Use empty family_id — handle_placeholder_click will first search for an
        # existing family containing the child before creating a new one.
        # Pass target_person_id explicitly so it doesn't depend on active_person_id
        self.handle_placeholder_click(role, "", target_person_id=person_id)

    def _handle_context_add_child(self, person_id: str) -> None:
        """Resolve the other-parent chooser, then add a child via the editor.

        Args:
            person_id: The clicked person who will be a parent of the new child.
        """
        from slaktbusken.services.diagram_lookup import find_partner_families
        from slaktbusken.ui.dialogs.add_child_parent_dialog import (
            NEW_FAMILY_SENTINEL,
            AddChildParentDialog,
        )

        data = self.project_service.data
        if data is None:
            return

        partner_families = find_partner_families(data, person_id)

        if partner_families:
            persons_by_id = {p.id: p for p in data.persons}
            dialog = AddChildParentDialog(
                partner_families,
                persons_by_id,
                person_id,
                parent=self.main_window,
            )
            if dialog.exec() != QDialog.DialogCode.Accepted:
                # Cancel: add nothing, do not open the editor.
                return
            chosen = dialog.chosen_family_id
            if chosen and chosen != NEW_FAMILY_SENTINEL:
                # Route through the existing-family path (same as in-graph
                # "Lägg till barn"): append child + ParentChildLink per partner.
                self.handle_placeholder_click(
                    "child", chosen, target_person_id=person_id
                )
                return
            # NEW_FAMILY_SENTINEL (or None) -> single-parent family with link.

        # No partner family, or "Annan/ingen andra förälder" chosen:
        # create a single-parent family. The empty-family_id child branch in
        # handle_placeholder_click now always adds the ParentChildLink.
        self.handle_placeholder_click("child", "", target_person_id=person_id)

    def _handle_delete_person(self, person_id: str) -> None:
        """Handle deletion of a person via context menu.

        Checks eligibility, computes consequences, shows confirmation
        dialog, and executes deletion if confirmed. Refreshes the UI
        afterwards.

        Args:
            person_id: The ID of the person to delete.
        """
        if _refuse_during_edit_session(self.project_service, self.main_window, "tar bort personer"):
            return

        # Check if the person can be deleted
        allowed, error_message = self.delete_service.can_delete(person_id)
        if not allowed:
            QMessageBox.warning(
                self.main_window,
                "Kan inte ta bort",
                error_message,
            )
            return

        # Compute consequences for the confirmation dialog
        consequences = self.delete_service.compute_consequences(person_id)

        # Show confirmation dialog
        dialog = DeletePersonDialog(self.main_window, consequences)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        # Execute deletion
        self.main_window.show_progress("Tar bort person...")
        QApplication.processEvents()
        try:
            self.delete_service.execute_deletion(person_id)
            self._update_status()

            # Refresh person list
            self.main_window.person_list_panel.refresh()

            # If the deleted person was the active diagram person, reset
            panel = self.main_window.diagram_panel
            if panel.active_person_id == person_id:
                # Switch to main person or first available person
                data = self.project_service.data
                main_id = data.project.main_person_id
                if main_id and main_id != person_id:
                    panel.set_active_person(main_id)
                elif data.persons:
                    panel.set_active_person(data.persons[0].id)
                else:
                    panel.set_active_person("")

            # Refresh diagram
            panel.set_project_folder(
                self.project_service.project_path.parent
                if self.project_service.project_path
                else None
            )
            panel.set_project_data(self.project_service.data)
            panel.set_person_box_config(self.app_settings_service._settings.person_box_config)

            self.main_window.statusBar().showMessage(
                f'"{consequences.person_name}" borttagen', 5000
            )
        finally:
            self.main_window.hide_progress()

    def _handle_filter_dna_matches(self, person_id: str) -> None:
        """Filter the Personlista to show the person and their DNA matches.

        Makes the right-clicked person active and shows them plus all persons
        who have at least one DnaMatch linking their profiles to this person's profiles.

        Args:
            person_id: The ID of the person to filter DNA matches for.
        """
        data = self.project_service.data
        if data is None:
            return

        # Select the right-clicked person in the person list after filtering
        panel = self.main_window.person_list_panel

        # Find all profile IDs belonging to this person
        person_profile_ids = {
            p.id for p in data.dna_profiles if p.person_id == person_id
        }

        if not person_profile_ids:
            QMessageBox.information(
                self.main_window,
                "Inga DNA-profiler",
                "Personen har inga DNA-profiler registrerade.",
            )
            return

        from slaktbusken.model.filtering.filter_model import FilterModel

        model = FilterModel()
        model.dna_clusters.dna_match_person_id = person_id
        panel.apply_filter_model(model)
        panel.select_person_in_list(person_id)

    def show_person_map(self, person_id: str) -> None:
        """Open map dialog showing places for a person's events."""
        from slaktbusken.services.map_data_service import build_markers_for_person
        from slaktbusken.ui.dialogs.map_dialog import MapDialog

        markers = build_markers_for_person(self.project_service.data, person_id)
        if not markers:
            QMessageBox.information(
                self.main_window,
                "Karta",
                "Personen har inga händelser kopplade till platser med koordinater.",
            )
            return

        # Resolve person name for dialog title
        person = next(
            (p for p in self.project_service.data.persons if p.id == person_id), None
        )
        if person and person.names:
            name = f"{person.names[0].given} {person.names[0].surname}".strip()
        else:
            name = person_id

        dialog = MapDialog(markers, f"Karta — {name}", parent=self.main_window)
        dialog.person_navigation_requested.connect(self._handle_map_navigation)
        dialog.exec()

    def show_all_events_map(self) -> None:
        """Open map dialog showing all project events."""
        from slaktbusken.services.map_data_service import build_markers_all_events
        from slaktbusken.ui.dialogs.map_dialog import MapDialog

        markers = build_markers_all_events(self.project_service.data)
        if not markers:
            QMessageBox.information(
                self.main_window,
                "Karta",
                "Inga platser med koordinater och händelser hittades i projektet.",
            )
            return

        dialog = MapDialog(markers, "Karta — Alla händelser", parent=self.main_window)
        dialog.person_navigation_requested.connect(self._handle_map_navigation)
        dialog.exec()

    def _handle_map_navigation(self, person_id: str) -> None:
        """Navigate to a person triggered from the map dialog."""
        person = next(
            (p for p in self.project_service.data.persons if p.id == person_id), None
        )
        if person is None:
            QMessageBox.warning(
                self.main_window, "Karta", "Personen kunde inte hittas."
            )
            return
        self.main_window.diagram_panel.set_active_person(person_id)

    def _show_relationship_for_person(self, person_id: str) -> None:
        """Open relationship calculator with the person pre-selected.

        Opens the RelationshipDialog and pre-selects person A as the
        right-clicked person and person B as the main person.

        Args:
            person_id: The ID of the right-clicked person.
        """
        from slaktbusken.ui.dialogs.relationship_dialog import RelationshipDialog

        if self.project_service.data is None:
            return

        main_person_id = self.project_service.data.project.main_person_id

        dialog = RelationshipDialog(
            data=self.project_service.data,
            parent=self.main_window,
        )

        # Pre-select person A (right-clicked) and person B (main person)
        if person_id:
            for idx, pid in dialog._person_id_map.items():
                if pid == person_id:
                    dialog._combo_a.setCurrentIndex(idx)
                    break
        if main_person_id:
            for idx, pid in dialog._person_id_map.items():
                if pid == main_person_id:
                    dialog._combo_b.setCurrentIndex(idx)
                    break

        dialog.exec()

    def handle_placeholder_click(self, role: str, family_id: str, target_person_id: str = "") -> None:
        """Add a new relative through the person editor inside one Edit_Session.

        The session starts before the editor opens. Cancel rolls everything back
        (including nested creations); on accept the new person and the family
        links are added inside the session and the commit marks the change once.
        See ``_add_relative_in_session`` for the parameters.
        """
        if self.project_service.data is None:
            return
        session = _begin_person_session(self.project_service, self.main_window)
        if session is None:
            return
        try:
            self._add_relative_in_session(role, family_id, target_person_id, session)
        except BaseException:
            _rollback_session_quietly(session)
            raise
        # Every normal path commits or rolls back itself; this is a safety net
        # for early returns so that a session never stays active.
        _rollback_session_quietly(session)

    def _add_relative_in_session(
        self, role: str, family_id: str, target_person_id: str, session
    ) -> None:
        """Handle click on a placeholder box to add a new person.

        Creates a new person via the person editor, then links them
        to the appropriate family based on the placeholder role.

        Args:
            role: The placeholder role ('father', 'mother', 'child', 'partner').
            family_id: The associated family ID, or empty string if none.
            target_person_id: Explicit target person ID (used by context menu).
                If empty, falls back to the diagram's active person.
        """
        from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
        from slaktbusken.model.id_generator import IDGenerator
        from slaktbusken.model.person import Name, Person
        from slaktbusken.services.id_registry import issue_person_id
        from slaktbusken.services.parent_service import build_new_parent_family
        from slaktbusken.ui.editors.person_editor import PersonEditor

        if self.project_service.data is None:
            return

        # Determine default sex based on role
        if role == "father":
            default_sex = "M"
        elif role == "mother":
            default_sex = "F"
        else:
            default_sex = "U"

        # Collect all existing IDs for the generator
        data = self.project_service.data
        existing_ids: set[str] = set()
        for p in data.persons:
            existing_ids.add(p.id)
        for f in data.families:
            existing_ids.add(f.id)
        for e in data.events:
            existing_ids.add(e.id)
        for pl in data.places:
            existing_ids.add(pl.id)
        for s in data.sources:
            existing_ids.add(s.id)

        id_gen = IDGenerator(existing_ids)
        new_id = issue_person_id(data, existing_ids)

        new_person = Person(
            id=new_id,
            sex=default_sex,
            names=[Name(type="birth", given="", surname="")],
        )

        # Capture active person ID BEFORE the modal dialog runs.
        # Use explicit target_person_id if provided (from context menu),
        # otherwise fall back to the diagram's active person (from placeholder click).
        active_id = target_person_id if target_person_id else self.main_window.diagram_panel.active_person_id

        # Refuse before the editor opens when the new person could not be
        # linked to anyone; otherwise it would be saved as an orphan.
        problem = find_add_relative_problem(data.families, role, family_id, active_id)
        if problem is not None:
            QMessageBox.warning(
                self.main_window, "Kan inte lägga till person", problem
            )
            return

        # Open editor for the new person
        dialog = _SessionDialog(self.main_window, session)
        dialog.setWindowTitle("Lägg till person")
        dialog.setMinimumSize(600, 700)
        layout = QVBoxLayout(dialog)

        editor = _construct_editor_in_session(
            session,
            PersonEditor,
            project_data=data,
            person=new_person,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
            project_folder=self.project_service.project_path.parent if self.project_service.project_path else None,
            project_service=self.project_service,
        )
        session.owner_title = editor.editor_title
        dialog.attach_editor(editor)
        layout.addWidget(editor)
        editor.save_requested.connect(dialog.accept)
        editor.cancel_requested.connect(dialog.reject)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return  # reject() rolled the session back

        saved = editor.saved_person
        if saved is None:
            _rollback_session_quietly(session)
            return

        # Add the new person to project data (inside the session)
        data.persons.append(saved)

        # Link to appropriate family

        if role in ("father", "mother"):
            if family_id:
                # Add as partner to existing family
                fam = next(
                    (f for f in data.families if f.id == family_id), None
                )
                if fam:
                    partner_role = "father" if role == "father" else "mother"
                    fam.partners.append(
                        FamilyPartner(person_id=saved.id, role=partner_role)
                    )
                    # Add parent_child_links for all children in this family
                    for child_id in fam.children:
                        fam.parent_child_links.append(
                            ParentChildLink(
                                child_id=child_id,
                                parent_id=saved.id,
                                parentage_type="biological",
                            )
                        )
            else:
                # Search for existing family where child is already a member
                partner_role = "father" if role == "father" else "mother"
                existing_family = None
                for f in data.families:
                    if active_id in f.children:
                        existing_family = f
                        break

                if existing_family:
                    # Add new parent to existing family
                    existing_family.partners.append(
                        FamilyPartner(person_id=saved.id, role=partner_role)
                    )
                    existing_family.parent_child_links.append(
                        ParentChildLink(child_id=active_id, parent_id=saved.id, parentage_type="biological")
                    )
                else:
                    # No existing family — create new one (first parent addition)
                    fam_id = id_gen.generate("family")
                    if active_id:
                        new_family = build_new_parent_family(
                            fam_id, saved.id, partner_role, active_id
                        )
                    else:
                        new_family = Family(
                            id=fam_id,
                            partners=[FamilyPartner(person_id=saved.id, role=partner_role)],
                        )
                    data.families.append(new_family)

        elif role == "child":
            if family_id:
                fam = next(
                    (f for f in data.families if f.id == family_id), None
                )
                if fam:
                    fam.children.append(saved.id)
                    # Add parent_child_links for all existing partners
                    for partner in fam.partners:
                        fam.parent_child_links.append(
                            ParentChildLink(
                                child_id=saved.id,
                                parent_id=partner.person_id,
                                parentage_type="biological",
                            )
                        )
            else:
                # Create new single-parent family with active person as partner
                # and new person as child. Always include a ParentChildLink so
                # the parent and child can see each other in the diagrams
                # (views draw parents/children from parent_child_links).
                if active_id:
                    fam_id = id_gen.generate("family")
                    new_family = Family(
                        id=fam_id,
                        partners=[FamilyPartner(person_id=active_id, role="partner")],
                        children=[saved.id],
                        parent_child_links=[
                            ParentChildLink(
                                child_id=saved.id,
                                parent_id=active_id,
                                parentage_type="biological",
                            )
                        ],
                    )
                    data.families.append(new_family)

        elif role == "partner":
            # Create a new family with active person and new person as partners
            if active_id:
                fam_id = id_gen.generate("family")
                new_family = Family(
                    id=fam_id,
                    partners=[
                        FamilyPartner(person_id=active_id, role="partner"),
                        FamilyPartner(person_id=saved.id, role="partner"),
                    ],
                    children=[],
                )
                data.families.append(new_family)

        # Commit the session (marks the project changed once) and refresh UI
        session.commit()
        self.main_window.show_progress("Uppdaterar...")
        QApplication.processEvents()
        try:
            self._update_status()
            self.main_window.person_list_panel.refresh()
            panel = self.main_window.diagram_panel
            panel.set_project_folder(self.project_service.project_path.parent if self.project_service.project_path else None)
            panel.set_project_data(data)
            panel.set_person_box_config(self.app_settings_service._settings.person_box_config)
        finally:
            self.main_window.hide_progress()

    def new_project(self) -> None:
        """Create a new project via the New Project dialog."""
        if not self._confirm_discard_changes():
            return

        from slaktbusken.ui.dialogs.new_project_dialog import NewProjectDialog

        default_folder = self.app_settings_service.get_default_folder()
        dialog = NewProjectDialog(parent=self.main_window, default_folder=default_folder)
        if dialog.exec() != NewProjectDialog.DialogCode.Accepted:
            return

        try:
            self.project_service.create_project(
                dialog.project_name, dialog.project_location
            )
            # Record in recent projects
            project_path = self.project_service.project_path
            if project_path is not None:
                self.app_settings_service.add_recent_project(str(project_path))
                self._refresh_recent_projects_menu()

            self._update_status()
            self._reset_person_list_filter()
            self._update_diagram_panel()
            self.main_window.statusBar().showMessage(
                f"Projekt '{dialog.project_name}' skapat", 5000
            )
        except OSError as e:
            QMessageBox.critical(
                self.main_window,
                "Fel",
                f"Kunde inte skapa projektet:\n{e}",
            )

    def open_project(self) -> None:
        """Open an existing project file."""
        if not self._confirm_discard_changes():
            return

        path, _ = QFileDialog.getOpenFileName(
            self.main_window,
            "Öppna projekt",
            "",
            "Släktbuske-filer (*.json.gz);;Alla filer (*)",
        )
        if not path:
            return

        self.main_window.show_progress("Laddar projekt...")
        QApplication.processEvents()
        try:
            self.project_service.open_project(Path(path))

            # Record in recent projects
            self.app_settings_service.add_recent_project(path)
            self._refresh_recent_projects_menu()

            self._update_status()
            self._reset_person_list_filter()
            self._update_diagram_panel()
            self.main_window.statusBar().showMessage("Projekt öppnat", 5000)
            self._show_recovery_message()
        except FileNotFoundError:
            QMessageBox.critical(
                self.main_window,
                "Fel",
                "Filen hittades inte.",
            )
        except Exception as e:
            if not self._report_open_failure(e):
                QMessageBox.critical(
                    self.main_window,
                    "Fel",
                    f"Kunde inte öppna projektet:\n{e}",
                )
        finally:
            self.main_window.hide_progress()

    def save_project(self) -> None:
        """Save the current project."""
        self.main_window.show_progress("Sparar projekt...")
        QApplication.processEvents()
        try:
            self.project_service.save_project()
            self._update_status()
            self.main_window.statusBar().showMessage("Projekt sparat", 5000)
        except MergeInProgressError as e:
            QMessageBox.warning(self.main_window, "Spara projekt", str(e))
        except (SaveConflict, SaveFailed) as e:
            # Nothing was replaced: the project stays open and dirty.
            QMessageBox.warning(self.main_window, "Spara projekt", e.message)
            self._update_status()
        except ImportSaveUnfinished as e:
            # The project file is saved; the translation files finish at next open.
            QMessageBox.warning(self.main_window, "Spara projekt", e.message)
            self._update_status()
        except Exception as e:
            QMessageBox.critical(
                self.main_window,
                "Fel",
                f"Kunde inte spara projektet:\n{e}",
            )
        finally:
            self.main_window.hide_progress()

    def import_gedcom(self) -> None:
        """Import a GEDCOM file into the current project."""
        if self.project_service.import_save_unfinished:
            QMessageBox.warning(self.main_window, "Importera GEDCOM", MSG_IMPORT_SAVE_UNFINISHED)
            return
        if _refuse_during_edit_session(self.project_service, self.main_window, "importerar"):
            return
        if self.project_service.project_path is None:
            QMessageBox.information(
                self.main_window,
                "Importera GEDCOM",
                MSG_IMPORT_NO_PROJECT,
            )
            return
        path, _ = QFileDialog.getOpenFileName(
            self.main_window,
            "Importera GEDCOM",
            "",
            "GEDCOM-filer (*.ged);;Alla filer (*)",
        )
        if not path:
            return

        self.main_window.show_progress("Importerar GEDCOM...")
        QApplication.processEvents()
        try:
            project_path = self.project_service.project_path
            if project_path is None:
                return

            result = self.import_service.run(
                self.project_service.data,
                Path(path),
                project_path.parent,
                self.project_service,
            )
            # The import works on a copy that the service adopts, so the data
            # object may have been replaced: read it again.
            project_data = self.project_service.data
            summary = self.import_service.format_result(result)
            self._update_status()
            self._update_diagram_panel()

            # Write detailed import log file
            log_path = self._write_import_log(result, Path(path), project_path.parent)

            # Show summary in dialog (with reference to log file if warnings exist)
            if result.warnings and log_path:
                summary += f"\n\nDetaljer sparade i:\n{log_path}"

            QMessageBox.information(
                self.main_window,
                "Import slutförd",
                summary,
            )

            # Prompt user to select main person if not already set
            if (
                project_data.project.main_person_id is None
                and project_data.persons
            ):
                self._prompt_select_main_person(project_data)

        except FileNotFoundError as e:
            QMessageBox.critical(
                self.main_window,
                "Fel",
                str(e),
            )
        except ImportAborted as e:
            # Nothing has changed; the working copy was dropped. No import
            # report is shown (Requirements 20.25 to 20.27).
            logger.error(
                "GEDCOM-importen avbröts (%s): %s\n%s",
                e.phase or "okänd fas",
                e.message_sv,
                e.traceback_text,
            )
            message = e.message_sv
            project_path = self.project_service.project_path
            if project_path is not None:
                abort_log = _write_abort_log(e, Path(path), project_path.parent)
                if abort_log is not None:
                    message += f"\n\nAlla detaljer finns i:\n{abort_log}"
            QMessageBox.critical(self.main_window, "Importen avbröts", message)
        except ImportServiceError as e:
            QMessageBox.critical(self.main_window, "Importfel", e.message)
        except Exception as e:
            QMessageBox.critical(
                self.main_window,
                "Importfel",
                f"Kunde inte importera GEDCOM-filen:\n{e}",
            )
        finally:
            self.main_window.hide_progress()

    def _write_import_log(self, result, gedcom_path: Path, project_folder: Path) -> Path | None:
        """Write a detailed import log file to the project's log folder.

        Args:
            result: The ImportResult from the GEDCOM import.
            gedcom_path: Path to the imported GEDCOM file.
            project_folder: The project folder root.

        Returns:
            Path to the written log file, or None if writing failed.
        """
        import re
        from datetime import datetime

        try:
            log_dir = project_folder / "log"
            log_dir.mkdir(parents=True, exist_ok=True)

            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            log_file = log_dir / f"import-log-{timestamp}.log"

            # Build ID → name lookup for readable warnings
            data = self.project_service.data
            id_to_name: dict[str, str] = {}
            for p in data.persons:
                if p.names:
                    name = f"{p.names[0].given} {p.names[0].surname}".strip()
                    id_to_name[p.id] = name
            for place in data.places:
                id_to_name[place.id] = place.name
            for source in data.sources:
                id_to_name[source.id] = source.title or source.id
            for family in data.families:
                partner_names = []
                for fp in family.partners:
                    if fp.person_id in id_to_name:
                        partner_names.append(id_to_name[fp.person_id])
                id_to_name[family.id] = " & ".join(partner_names) if partner_names else family.id

            def _resolve_ids(text: str) -> str:
                """Replace entity IDs with human-readable names in warning text."""
                def _replace_match(m):
                    entity_id = m.group(1)
                    name = id_to_name.get(entity_id)
                    if name:
                        return f"{name} [{entity_id}]"
                    return entity_id
                # Match patterns like "place_5", "person_123", "family_7", "source_42"
                return re.sub(r'\b((?:place|person|family|source|event|media)_\d+)\b', _replace_match, text)

            lines = []
            lines.append(f"GEDCOM Import Log — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            lines.append(f"Fil: {gedcom_path.name}")
            lines.append("")
            lines.append("== Sammanfattning ==")
            lines.append(f"  Personer tillagda: {result.persons_added}")
            lines.append(f"  Personer uppdaterade: {result.persons_updated}")
            lines.append(f"  Familjer tillagda: {result.families_added}")
            if result.families_updated:
                lines.append(f"  Familjer uppdaterade: {result.families_updated}")
            lines.append(f"  Händelser tillagda: {result.events_added}")
            lines.append(f"  Källor tillagda: {result.sources_added}")
            lines.append(f"  Platser tillagda: {result.places_added}")
            lines.append(f"  Varningar: {len(result.warnings)}")
            lines.append("")

            if result.warnings:
                lines.append("== Varningar ==")
                for i, warning in enumerate(result.warnings, 1):
                    lines.append(f"  {i}. {_resolve_ids(warning)}")
                lines.append("")

            log_file.write_text("\n".join(lines), encoding="utf-8")
            return log_file
        except Exception as e:
            logger.warning("Kunde inte skriva importlogg: %s", e)
            return None

    def export_gedcom(self) -> None:
        """Export the current project to a GEDCOM file."""
        path, _ = QFileDialog.getSaveFileName(
            self.main_window,
            "Exportera GEDCOM",
            "",
            "GEDCOM-filer (*.ged);;Alla filer (*)",
        )
        if not path:
            return

        self.main_window.show_progress("Exporterar GEDCOM...")
        QApplication.processEvents()
        try:
            project_data = self.project_service.data
            project_path = self.project_service.project_path
            if project_path is None:
                return

            result = self.export_service.run(
                project_data, Path(path), project_path.parent
            )
            summary = self.report_service.format_export_result(result)

            QMessageBox.information(
                self.main_window,
                "Export slutförd",
                summary,
            )
        except Exception as e:
            QMessageBox.critical(
                self.main_window,
                "Exportfel",
                f"Kunde inte exportera GEDCOM-filen:\n{e}",
            )
        finally:
            self.main_window.hide_progress()

    def close_project(self) -> None:
        """Close the current project after confirming unsaved changes."""
        if not self._confirm_discard_changes():
            return

        self._close_research_overview()
        self._close_candidate_register()
        self.project_service.close_project()
        self._update_status()
        self._update_diagram_panel()
        self._reset_person_list_filter()
        self.main_window.statusBar().showMessage("Projekt stängt", 5000)

    def show_main_person(self) -> None:
        """Navigate to the main person in the current diagram view."""
        if self.project_service.data is None:
            return

        main_id = self.project_service.data.project.main_person_id
        if not main_id:
            QMessageBox.information(
                self.main_window,
                "Ingen huvudperson",
                "Ingen huvudperson är vald för detta projekt.",
            )
            return

        self.main_window.diagram_panel.set_active_person(main_id)

    def show_relationship_calculator(self) -> None:
        """Open the relationship calculator dialog.

        Creates and displays the RelationshipDialog, passing the current
        project data for relationship computation.
        """
        from slaktbusken.ui.dialogs.relationship_dialog import RelationshipDialog

        dialog = RelationshipDialog(
            data=self.project_service.data,
            parent=self.main_window,
        )
        dialog.exec()

    def show_person_checks(self) -> None:
        """Open the Kontrollera personer dialog."""
        from slaktbusken.ui.dialogs.kontrollera_personer_dialog import (
            KontrolleraPersonerDialog,
        )
        from slaktbusken.persistence.settings_io import write_settings

        config = self.project_service.settings.person_check_config
        dialog = KontrolleraPersonerDialog(
            data=self.project_service.data,
            config=config,
            project_folder=(
                self.project_service.project_path.parent
                if self.project_service.project_path
                else None
            ),
            parent=self.main_window,
        )
        dialog.exec()

        # Save updated config
        self.project_service.settings.person_check_config = dialog.config
        if self.project_service.project_path is not None:
            settings_file = self.project_service.project_path.parent / "settings.json"
            try:
                write_settings(self.project_service.settings, settings_file)
            except OSError as e:
                from PySide6.QtWidgets import QMessageBox

                QMessageBox.warning(
                    self.main_window,
                    "Fel",
                    f"Kunde inte spara kontrollinställningarna:\n{e}",
                )

        # Navigate to selected person if double-clicked
        if dialog.selected_person_id:
            self.main_window.diagram_panel.set_active_person(
                dialog.selected_person_id
            )

    def show_settings(self) -> None:
        """Open the settings dialog for program-level preferences.

        All settings are stored at the application level and can be
        changed regardless of whether a project is open.
        """
        from slaktbusken.ui.dialogs.settings_dialog import SettingsDialog

        # Read current settings from app-level
        app_settings = self.app_settings_service._settings

        # Determine current project path for default project UI
        current_project_path = self.project_service.project_path

        dialog = SettingsDialog(
            person_box_config=app_settings.person_box_config,
            diagram_settings=app_settings.diagram_settings,
            person_list_config=app_settings.person_list_config,
            app_settings_service=self.app_settings_service,
            current_project_path=current_project_path,
            parent=self.main_window,
        )

        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return

        # Save all settings to app-level
        app_settings.startup_mode = dialog.startup_mode
        app_settings.theme = dialog.theme
        app_settings.magnifier_zoom = dialog.magnifier_zoom
        app_settings.magnifier_size = dialog.magnifier_size
        app_settings.person_box_config = dialog.person_box_config
        app_settings.diagram_settings = dialog.diagram_settings
        app_settings.person_list_config = dialog.person_list_config
        # The header menu and the dialog both control the research column.
        app_settings.column_visibility.research = app_settings.person_list_config.research
        self.app_settings_service.save(app_settings)

        # Apply theme
        self._apply_theme(app_settings.theme)

        # Apply to diagram panel for immediate re-render.
        panel = self.main_window.diagram_panel
        panel.set_person_box_config(app_settings.person_box_config)
        panel.set_diagram_settings(app_settings.diagram_settings)
        panel.set_magnifier_settings(
            app_settings.magnifier_zoom, app_settings.magnifier_size
        )

        # Apply person list config
        self.main_window.person_list_panel.apply_person_list_config(
            app_settings.person_list_config
        )

    def show_source_editor(self) -> None:
        """Open the source editor dialog.

        Creates a SourceEditor wrapped in a QDialog, showing the current
        project's sources for viewing, editing, and linking.
        """
        from slaktbusken.ui.editors.source_editor import SourceEditor

        project_data = self.project_service.data

        dialog = QDialog(self.main_window)
        dialog.setWindowTitle("Källredigerare")
        dialog.setMinimumSize(800, 600)
        layout = QVBoxLayout(dialog)

        editor = SourceEditor(
            project_data=project_data,
            project_folder=self.project_service.project_path.parent if self.project_service.project_path else None,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
        )
        layout.addWidget(editor)

        # Cancel closes the dialog; save stays open (editor shows confirmation)
        editor.cancel_requested.connect(dialog.reject)

        # Mark project dirty on save
        editor.save_requested.connect(self.project_service.mark_changed)
        editor.save_requested.connect(self._update_status)
        # Media added before Spara is already in the project data.
        editor.media_added.connect(self.project_service.mark_changed)

        self._exec_source_editor_dialog(dialog, editor)

    def _exec_source_editor_dialog(self, dialog: QDialog, editor) -> None:
        """Run a source editor dialog and honour "Filtrera källans personer".

        The signal only closes the dialog; the person list is filtered after
        exec() returns, so the filtered view is showing back in the main window.
        Filtering is a view change and does not mark the project dirty.
        """
        requested: list[str] = []

        def _on_filter(source_id: str) -> None:
            requested.append(source_id)
            dialog.accept()

        editor.filter_persons_requested.connect(_on_filter)
        dialog.exec()
        if requested:
            self._filter_persons_by_source(requested[-1])

    def _filter_persons_by_source(self, source_id: str) -> None:
        """Show only the persons connected to a source in the Personlista."""
        from slaktbusken.model.filtering.filter_model import FilterModel

        if self.project_service.data is None:
            return
        model = FilterModel()
        model.events_places.source_id = source_id
        self.main_window.person_list_panel.apply_filter_model(model)

    def show_place_editor(self) -> None:
        """Open the place editor dialog.

        Creates a PlaceEditor wrapped in a QDialog, showing the current
        project's places for viewing, editing, and linking.
        """
        from slaktbusken.ui.editors.place_editor import PlaceEditor
        from slaktbusken.services.photo_service import PhotoService

        project_data = self.project_service.data
        project_folder = self.project_service.project_path.parent if self.project_service.project_path else None
        foto_mapp = (project_folder / "media" / "photos") if project_folder else Path("media/photos")
        photo_service = PhotoService(project_data, foto_mapp)

        dialog = QDialog(self.main_window)
        dialog.setWindowTitle("Platsredigerare")
        dialog.setMinimumSize(900, 900)
        layout = QVBoxLayout(dialog)

        editor = PlaceEditor(
            project_data=project_data,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
            photo_service=photo_service,
            project_service=self.project_service,
        )
        layout.addWidget(editor)

        # Cancel closes the dialog; save stays open (editor shows confirmation)
        editor.cancel_requested.connect(dialog.reject)

        # Mark project dirty when a place is saved
        editor.save_requested.connect(self.project_service.mark_changed)
        editor.save_requested.connect(self._update_status)

        # Connect person open signal to open person editor
        editor.person_open_requested.connect(self.open_person_editor)

        dialog.exec()
        # Deleting a place marks the project changed without a save signal.
        self._update_status()

    def _refuse_translation_editor(self, title: str) -> bool:
        """Refuse a translation editor while an import waits to be saved or is unfinished."""
        from slaktbusken.ui.merge.recovery_dialogs import translation_edit_refusal

        message = translation_edit_refusal(self.project_service)
        if message:
            QMessageBox.warning(self.main_window, title, message)
            return True
        return False

    def show_place_translation_editor(self) -> None:
        """Open the place translation editor dialog.

        Creates a PlaceTranslationEditor wrapped in a QDialog, allowing
        the user to view, add, edit, and remove GEDCOM-to-App_JSON place
        translation mappings.
        """
        from slaktbusken.ui.editors.place_translation_editor import (
            PlaceTranslationEditor,
        )

        if self._refuse_translation_editor("Platsöversättningar"):
            return

        project_data = self.project_service.data
        project_path = self.project_service.project_path
        if project_path is None:
            return

        dialog = QDialog(self.main_window)
        dialog.setWindowTitle("Platsöversättningar")
        dialog.setMinimumSize(700, 500)
        layout = QVBoxLayout(dialog)

        editor = PlaceTranslationEditor(
            translation_service=self.translation_service,
            project_data=project_data,
            project_path=project_path.parent,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
            project_service=self.project_service,
        )
        layout.addWidget(editor)

        # Load existing translation data
        try:
            editor.load_data()
        except Exception as e:
            logger.warning("Kunde inte ladda platsöversättningar: %s", e)

        dialog.exec()

        # If the editor saved changes, mark project dirty
        if editor.is_dirty:
            self.project_service.mark_changed()
            self._update_status()

    def show_source_translation_editor(self) -> None:
        """Open the source translation editor dialog.

        Creates a SourceTranslationEditor wrapped in a QDialog, allowing
        the user to view, add, edit, and remove GEDCOM-to-App_JSON source
        translation mappings.
        """
        from slaktbusken.ui.editors.source_translation_editor import (
            SourceTranslationEditor,
        )

        if self._refuse_translation_editor("Källöversättningar"):
            return

        project_data = self.project_service.data
        project_path = self.project_service.project_path
        if project_path is None:
            return

        dialog = QDialog(self.main_window)
        dialog.setWindowTitle("Källöversättningar")
        dialog.setMinimumSize(700, 500)
        layout = QVBoxLayout(dialog)

        editor = SourceTranslationEditor(
            translation_service=self.translation_service,
            project_data=project_data,
            project_path=project_path.parent,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
            project_service=self.project_service,
        )
        layout.addWidget(editor)

        # Load existing translation data
        try:
            editor.load_data()
        except Exception as e:
            logger.warning("Kunde inte ladda källöversättningar: %s", e)

        dialog.exec()

        # If the editor saved changes, mark project dirty
        if editor.is_dirty:
            self.project_service.mark_changed()
            self._update_status()

    def show_dna_editor(self) -> None:
        """Open the DNA editor dialog.

        Creates a DnaEditor wrapped in a QDialog, showing the current
        project's DNA companies, profiles, matches, segments, clusters,
        and triangulations for viewing, editing, and management.
        """
        from slaktbusken.ui.editors.dna_editor import DnaEditor

        project_data = self.project_service.data

        dialog = QDialog(self.main_window)
        dialog.setWindowTitle("DNA-redigerare")
        dialog.setMinimumSize(900, 650)
        layout = QVBoxLayout(dialog)

        editor = DnaEditor(
            project_data=project_data,
            project_path=self.project_service.project_path,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
        )
        layout.addWidget(editor)

        dialog.exec()

        # Mark project dirty if any DNA data was modified
        self.project_service.mark_changed()
        self._update_status()

    # ------------------------------------------------------------------
    # Research
    # ------------------------------------------------------------------

    def show_research_for_entity(
        self, entity_type: str, entity_id: str, person_filter: str | None = None
    ) -> None:
        """Show the research overview filtered to the cases about one entity.

        With *person_filter* the overview is also filtered to that person.
        """
        self.show_research_overview("cases", person_filter=person_filter)
        window = getattr(self, "_research_overview", None)
        if window is not None:
            window.filter_to_entity(entity_type, entity_id)

    def show_research_overview(
        self, initial_mode: str = "cases", person_filter: str | None = None
    ) -> None:
        """Show the research overview window in the given mode.

        There is one overview window. When it is already open it is raised and
        switched to *initial_mode*. The window refreshes itself whenever
        research data changes. An earlier person filter is cleared unless
        *person_filter* is given.
        """
        from PySide6.QtCore import Qt as _Qt

        from slaktbusken.ui.dialogs.delete_research_case_dialog import (
            confirm_and_delete_case,
        )
        from slaktbusken.ui.research_overview import ResearchOverview

        if self.project_service.project_path is None:
            return
        data = self.project_service.data

        window = getattr(self, "_research_overview", None)
        if window is not None and window._data is not data:
            # A different project was opened since: start over with the new data.
            window.close()
            window = None

        if window is None:
            window = ResearchOverview(data, initial_mode, parent=self.main_window)
            window.setWindowFlag(_Qt.WindowType.Window, True)
            window.resize(900, 520)
            # Not a dialog, so it opts in to remembering its size and place.
            window.setProperty("rememberGeometry", True)
            window.open_case_requested.connect(self.open_research_case)
            window.create_case_requested.connect(lambda: self.open_research_case())
            window.open_action_requested.connect(
                lambda case_id, action_id: self.open_research_case(
                    case_id, select_action_id=action_id
                )
            )
            window.delete_case_requested.connect(
                lambda case_id: confirm_and_delete_case(
                    window, self.project_service, case_id
                )
            )
            # Views that show research content rebuild when research changes.
            self.research_changed.connect(window.refresh)
            window.setAttribute(_Qt.WidgetAttribute.WA_DeleteOnClose, True)
            window.destroyed.connect(lambda *_: self._forget_research_overview())
            self._research_overview = window
        else:
            window.set_mode(initial_mode)
            window.refresh()

        if person_filter is not None or window.person_filter() is not None:
            window.set_person_filter(person_filter)

        window.show()
        window.raise_()
        window.activateWindow()

    # ------------------------------------------------------------------
    # Merge gateway (MergeGateway protocol)
    # ------------------------------------------------------------------

    def _register_merge_gateway(self) -> None:
        """Create the editor registry and signal bridge, and register as gateway."""
        from slaktbusken.services.editor_registry import EditorRegistry
        from slaktbusken.ui.merge.merge_gateway import set_merge_gateway
        from slaktbusken.ui.merge.merge_signals import MergeSignals

        self.editor_registry = EditorRegistry()
        self.project_service.set_editor_registry(self.editor_registry)
        self._merge_signals = MergeSignals()
        self.project_service.add_merge_listener(self._merge_signals.changed.emit)
        self._candidate_register = None
        self._comparison_window = None
        set_merge_gateway(self)
        self._register_merge_executor()

    def _register_merge_executor(self) -> None:
        """Register the engine adapter the Merge_Review wizard executes through."""
        from slaktbusken.ui.merge.merge_gateway import set_merge_executor
        from slaktbusken.ui.merge.merge_runner import ThreadedMergeExecutor

        set_merge_executor(
            ThreadedMergeExecutor(self.project_service, self.editor_registry)
        )

    def _translation_for_planning(self):
        """Translation data of the open project, or None when unreadable."""
        from slaktbusken.persistence import translation_io

        path = self.project_service.project_path
        if path is None:
            return None
        try:
            return translation_io.read_all(Path(path).parent / "translation")
        except Exception:  # noqa: BLE001 - planning then runs without mappings
            logger.exception("Översättningsfilerna kunde inte läsas för planeringen.")
            return None

    def open_merge_review(self, person_1_id: str, person_2_id: str) -> None:
        """Open the Merge_Review wizard for two persons (from the comparison window)."""
        from slaktbusken.ui.merge.merge_review_wizard import (
            MergeReviewWizard,
            ensure_saved_before_merge,
        )

        if self.project_service.project_path is None:
            return
        if _refuse_during_edit_session(
            self.project_service, self.main_window, "slår ihop personer"
        ):
            return
        parent = self._comparison_window or self.main_window
        was_saved = self.project_service.is_saved_state()
        allowed = ensure_saved_before_merge(self.project_service, self.editor_registry, parent)
        if not was_saved:
            self._update_status()
        if not allowed:
            return
        try:
            wizard = MergeReviewWizard(
                self.project_service,
                [person_1_id, person_2_id],
                editor_registry=self.editor_registry,
                translation_provider=self._translation_for_planning,
                parent=parent,
            )
        except Exception as exc:  # noqa: BLE001 - e.g. MergeRefusal
            QMessageBox.warning(parent, "Sammanslagning", str(exc))
            return
        wizard.exec()
        self._after_merge_review(wizard, parent)

    def _after_merge_review(self, wizard, parent) -> None:
        """Refresh views and report the outcome of a finished Merge_Review."""
        from slaktbusken.ui.merge.recovery_dialogs import ask_show_history

        self._update_status()
        if not wizard.executed:
            return
        self._update_diagram_panel()
        result = wizard.last_result
        text = result.message if result is not None and result.message else "Sammanslagningen är klar."
        if result is not None and result.recovery_message:
            text = f"{text}\n{result.recovery_message}"
        self.main_window.statusBar().showMessage("Sammanslagningen är klar.", 5000)
        survivor = result.survivor_id if result is not None else ""
        if ask_show_history(parent, text) and survivor:
            self.open_history(survivor)

    def _report_open_failure(self, exc: Exception) -> bool:
        """Show a Recovery_Refusal for *exc*. Returns True when it was one."""
        from slaktbusken.services.commit.recovery import RecoveryRefusedError
        from slaktbusken.ui.merge.recovery_dialogs import (
            log_recovery_refusal,
            show_recovery_refusal,
        )

        if not isinstance(exc, RecoveryRefusedError):
            return False
        log_recovery_refusal(exc.refusal)
        self.main_window.hide_progress()
        show_recovery_refusal(self.main_window, str(exc))
        return True

    def _show_recovery_message(self) -> None:
        """Tell the user about a recovery that ran while opening the project."""
        from slaktbusken.ui.merge.recovery_dialogs import show_recovery_outcome

        from slaktbusken.services.commit.translation_commit import (
            MSG_RECOVERY_COMPLETED,
            MSG_RECOVERY_ROLLED_BACK,
        )
        from slaktbusken.ui.merge.recovery_dialogs import INTERRUPTED_SAVE_TITLE

        message = self.project_service.last_recovery_message
        if message in (MSG_RECOVERY_COMPLETED, MSG_RECOVERY_ROLLED_BACK):
            show_recovery_outcome(self.main_window, message, INTERRUPTED_SAVE_TITLE)
        else:
            show_recovery_outcome(self.main_window, message)

    @property
    def merge_changed(self):
        """Signal emitted after merge candidates or merge history changed."""
        return self._merge_signals.changed

    def open_comparison(self, person_1_id: str = "", person_2_id: str = "") -> None:
        """Open the person comparison window with the given persons preselected.

        The window module is imported here so the application still starts
        when it is not available; a short status message is shown instead.
        """
        if self.project_service.project_path is None:
            return
        requested = [p for p in (person_1_id, person_2_id) if p]
        resolved_ids: list[str] = []
        for pid in requested:
            resolved = self._resolve_person_request(pid)
            if resolved is None:
                return
            resolved_ids.append(resolved)
        if len(resolved_ids) == 2 and resolved_ids[0] == resolved_ids[1]:
            resolved_ids = resolved_ids[:1]
        person_1_id = resolved_ids[0] if resolved_ids else ""
        person_2_id = resolved_ids[1] if len(resolved_ids) > 1 else ""
        try:
            from slaktbusken.ui.merge.person_comparison_window import (
                open_comparison_window,
            )
        except ImportError:
            self.main_window.statusBar().showMessage(
                "Jämförelsefönstret är inte tillgängligt.", 5000
            )
            return

        import shiboken6

        window = self._comparison_window
        if window is not None and not shiboken6.isValid(window):
            window = self._comparison_window = None
        if window is not None:
            # Reuse the existing window when it already shows the requested
            # pair (or no pair was requested); otherwise open a new one.
            wanted = {p for p in (person_1_id, person_2_id) if p}
            shown = {p for p in window.slot_persons() if p}
            if not wanted or wanted == shown:
                window.show()
                window.raise_()
                window.activateWindow()
                return

        window = open_comparison_window(
            self.main_window,
            self.project_service,
            person_1_id or None,
            person_2_id or None,
            state_store=lambda: self.app_settings_service._settings.comparison_window_state,
        )
        window.setProperty("rememberGeometry", True)
        window.continue_to_merge_requested.connect(self.open_merge_review)
        window.destroyed.connect(
            lambda *_a, w=window: self._forget_comparison_window(w)
        )
        self._comparison_window = window

    def _on_compare_requested(self, ids: list) -> None:
        """Open the comparison for one or two ids (person-list order)."""
        if self.project_service.project_path is None or len(ids) not in (1, 2):
            return
        self.open_comparison(ids[0], ids[1] if len(ids) == 2 else "")

    def _on_mark_candidates_requested(self, ids: list) -> None:
        """Mark exactly two persons as candidates; never starts a merge."""
        if self.project_service.project_path is None or len(ids) != 2:
            return
        self.mark_candidates(ids[0], ids[1])

    def _forget_comparison_window(self, window) -> None:
        if self._comparison_window is window:
            self._comparison_window = None

    def mark_candidates(self, person_1_id: str, person_2_id: str) -> None:
        """Mark two persons as merge candidates, or open the existing candidate."""
        from slaktbusken.services.project_service import ValidationError

        if self.project_service.project_path is None:
            return
        try:
            candidate, _created = self.project_service.get_or_create_merge_candidate(
                person_1_id, person_2_id
            )
        except (ValidationError, KeyError) as exc:
            text = "\n".join(exc.errors) if isinstance(exc, ValidationError) else str(exc)
            QMessageBox.warning(self.main_window, "Sammanslagningskandidat", text)
            return
        self._update_status()
        self.open_candidate(candidate.id)

    def open_candidate(self, candidate_id: str) -> None:
        """Open the editor for one merge candidate."""
        from slaktbusken.ui.merge.candidate_editor_dialog import CandidateEditorDialog

        if self.project_service.project_path is None:
            return
        dialog = CandidateEditorDialog(
            self.project_service,
            candidate_id,
            parent=self.main_window,
            registry=self.editor_registry,
        )
        dialog.exec()
        self._update_status()

    def open_register(self, person_id: str | None = None) -> None:
        """Show the candidate register, optionally filtered to one person."""
        from PySide6.QtCore import Qt as _Qt

        from slaktbusken.ui.merge.candidate_register_window import (
            CandidateRegisterWindow,
        )

        if self.project_service.project_path is None:
            return
        window = self._candidate_register
        if window is None:
            window = CandidateRegisterWindow(
                self.project_service,
                gateway=self,
                registry=self.editor_registry,
                parent=self.main_window,
            )
            window.setWindowFlag(_Qt.WindowType.Window, True)
            window.setAttribute(_Qt.WidgetAttribute.WA_DeleteOnClose, True)
            window.setProperty("rememberGeometry", True)
            window.destroyed.connect(lambda *_: setattr(self, "_candidate_register", None))
            self.research_changed.connect(window.schedule_refresh)
            self._candidate_register = window
        window.set_person_filter(person_id)
        window.refresh()
        window.show()
        window.raise_()
        window.activateWindow()

    def open_history(self, person_id: str | None = None) -> None:
        """Open the merge history window, scoped to one person when given.

        The window reaches this application through the registered merge gateway.
        """
        from slaktbusken.ui.merge.merge_history_window import open_merge_history_window

        if self.project_service.project_path is None:
            self.main_window.statusBar().showMessage("Inget projekt är öppet.", 5000)
            return
        open_merge_history_window(self.project_service, person_id, parent=self.main_window)

    def _close_candidate_register(self) -> None:
        window = getattr(self, "_candidate_register", None)
        if window is not None:
            window.close()
            self._candidate_register = None

    def _forget_research_overview(self) -> None:
        self._research_overview = None

    def _close_research_overview(self) -> None:
        window = getattr(self, "_research_overview", None)
        if window is not None:
            window.close()
            self._research_overview = None

    def open_research_case(
        self,
        case_id: Optional[str] = None,
        prepopulate=None,
        select_action_id: Optional[str] = None,
    ) -> None:
        """Open the research case editor in a dialog.

        Args:
            case_id: The case to edit, or None to create a new one.
            prepopulate: For a new case, a ``ResearchEntityLink`` to use as the
                primary entity (for example the person the user came from).
            select_action_id: An action to select when the editor opens.

        Saving commits through the project service, which marks the project
        changed and notifies open views. Cancelling or closing the dialog
        discards the editor's working copy and leaves the project untouched.
        """
        from slaktbusken.ui.editors.research_case_editor import ResearchCaseEditor

        if self.project_service.project_path is None:
            return

        # Open on top of whatever dialog the user came from (an entity editor
        # keeps its unsaved edits underneath), else the overview or main window.
        from PySide6.QtWidgets import QApplication as _QApp

        parent = (
            _QApp.activeModalWidget()
            or getattr(self, "_research_overview", None)
            or self.main_window
        )
        dialog = QDialog(parent)
        dialog.setWindowTitle("Forskningsärende")
        dialog.setMinimumSize(760, 700)
        layout = QVBoxLayout(dialog)

        try:
            editor = ResearchCaseEditor(
                self.project_service, case_id, prepopulate, parent=dialog,
                registry=getattr(self, "editor_registry", None),
            )
        except KeyError:
            # The case was deleted (for example in another window) before opening.
            self._update_status()
            return
        layout.addWidget(editor)

        editor.save_requested.connect(lambda _case_id: dialog.accept())
        editor.cancel_requested.connect(dialog.reject)
        editor.deleted.connect(lambda _case_id: dialog.accept())
        editor.open_entity_requested.connect(self._open_research_linked_entity)
        if select_action_id:
            editor.select_action(select_action_id)

        dialog.exec()
        self._update_status()

    # --- ResearchGateway (used by the entity editors' research tabs) ---

    def open_research_action(self, case_id: str, action_id: str) -> None:
        """Open the case that owns an action and select the action."""
        self.open_research_case(case_id, select_action_id=action_id)

    def create_research_case(self, entity_type: str, entity_id: str) -> None:
        """Create a case about an entity; the entity becomes its primary entity."""
        from slaktbusken.model.research_case import ResearchEntityLink

        self.open_research_case(None, ResearchEntityLink(entity_type, entity_id))

    def link_research_case(self, entity_type: str, entity_id: str) -> None:
        """Let the user pick an existing case and link the entity to it."""
        from slaktbusken.ui.dialogs.research_case_picker_dialog import (
            ResearchCasePickerDialog,
        )
        from PySide6.QtWidgets import QApplication as _QApp

        if self.project_service.project_path is None:
            return
        parent = _QApp.activeModalWidget() or self.main_window
        case_id = ResearchCasePickerDialog.pick(
            self.project_service.data, entity_type, entity_id, parent
        )
        if case_id:
            self.project_service.link_research_case_entity(case_id, entity_type, entity_id)
            self._update_status()

    def unlink_research_case(self, case_id: str, entity_type: str, entity_id: str) -> None:
        """Remove the association between a case and an entity after confirming.

        Only the link is removed; the case and everything in it are kept.
        """
        from PySide6.QtWidgets import QApplication as _QApp
        from PySide6.QtWidgets import QMessageBox

        parent = _QApp.activeModalWidget() or self.main_window
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Ta bort kopplingen")
        box.setText(
            "Kopplingen mellan forskningsärendet och objektet tas bort. "
            "Själva forskningsärendet och dess innehåll behålls."
        )
        cancel = box.addButton("Avbryt", QMessageBox.ButtonRole.RejectRole)
        confirm = box.addButton("Ta bort kopplingen", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(cancel)
        box.exec()
        if box.clickedButton() is not confirm:
            return
        try:
            self.project_service.unlink_research_case_entity(case_id, entity_type, entity_id)
        except KeyError:
            pass
        self._update_status()

    def _open_research_linked_entity(self, entity_type: str, entity_id: str) -> None:
        """Go to a linked entity from the case editor, keeping its unsaved edits.

        The editor dialog stays open underneath, so nothing is discarded.
        Only persons have a dedicated editor to go to so far.
        """
        if entity_type == "person":
            self.open_person_editor(entity_id)
        elif entity_type in ("source", "media"):
            self._open_single_entity_editor(entity_type, entity_id)

    def _open_single_entity_editor(self, entity_type: str, entity_id: str) -> None:
        """Open the source or media editor on one entity (modal, on top)."""
        from PySide6.QtWidgets import QApplication as _QApp

        data = self.project_service.data
        parent = _QApp.activeModalWidget() or self.main_window
        dialog = QDialog(parent)
        dialog.setMinimumSize(800, 600)
        layout = QVBoxLayout(dialog)
        if entity_type == "source":
            from slaktbusken.ui.editors.source_editor import SourceEditor

            source = next((s for s in data.sources if s.id == entity_id), None)
            if source is None:
                return
            dialog.setWindowTitle("Källredigerare")
            editor = SourceEditor(
                project_data=data,
                source=source,
                project_folder=self.project_service.project_path.parent
                if self.project_service.project_path
                else None,
                parent=dialog,
                registry=getattr(self, "editor_registry", None),
            )
        else:
            from slaktbusken.ui.editors.media_editor import MediaEditor

            media = next((m for m in data.media if m.id == entity_id), None)
            if media is None:
                return
            dialog.setWindowTitle("Mediaredigerare")
            editor = MediaEditor(
                project_data=data,
                media_item=media,
                parent=dialog,
                registry=getattr(self, "editor_registry", None),
            )
        layout.addWidget(editor)
        if hasattr(editor, "cancel_requested"):
            editor.cancel_requested.connect(dialog.reject)
        saved: list[bool] = []
        if hasattr(editor, "save_requested"):
            editor.save_requested.connect(lambda: saved.append(True))
        if hasattr(editor, "media_added"):
            editor.media_added.connect(lambda: saved.append(True))
        if entity_type == "source":
            self._exec_source_editor_dialog(dialog, editor)
        else:
            dialog.exec()
        # The editors change project data in place, so a save marks it changed.
        if saved or entity_type == "media":
            self.project_service.mark_changed()
            self._update_status()

    def show_provider_editor(self) -> None:
        """Open the provider editor dialog.

        Creates a ProviderEditor wrapped in a QDialog, allowing the
        user to manage source providers (Leverantörer) and source types
        (Källtyper).
        """
        from slaktbusken.ui.editors.provider_editor import ProviderEditor

        project_data = self.project_service.data
        if project_data is None:
            return

        dialog = QDialog(self.main_window)
        dialog.setWindowTitle("Käll-leverantörer")
        dialog.setMinimumSize(700, 500)
        layout = QVBoxLayout(dialog)

        editor = ProviderEditor(
            project_data=project_data,
            parent=dialog,
            registry=getattr(self, "editor_registry", None),
        )
        layout.addWidget(editor)

        dialog.exec()

        # ProviderEditor modifies project_data in-place, mark dirty
        self.project_service.mark_changed()
        self._update_status()

    def confirm_close(self) -> bool:
        """Check if the application can close (confirm unsaved changes).

        Returns:
            True if the application may close, False to cancel.
        """
        return self._confirm_discard_changes()

    def open_recent_project(self, path: str) -> None:
        """Open a project from the recent projects list.

        Follows the same procedure as the regular open-project action
        but uses the provided path directly instead of a file dialog.

        Args:
            path: The file path of the project to open.
        """
        if not self._confirm_discard_changes():
            return

        self.main_window.show_progress("Laddar projekt...")
        QApplication.processEvents()
        try:
            self.project_service.open_project(Path(path))

            # Record in recent projects (moves to top)
            self.app_settings_service.add_recent_project(path)
            self._refresh_recent_projects_menu()

            self._update_status()
            self._reset_person_list_filter()
            self._update_diagram_panel()
            self.main_window.statusBar().showMessage("Projekt öppnat", 5000)
            self._show_recovery_message()
        except FileNotFoundError:
            QMessageBox.critical(
                self.main_window,
                "Fel",
                "Filen hittades inte.",
            )
        except Exception as e:
            if not self._report_open_failure(e):
                QMessageBox.critical(
                    self.main_window,
                    "Fel",
                    f"Kunde inte öppna projektet:\n{e}",
                )
        finally:
            self.main_window.hide_progress()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _prompt_select_main_person(self, project_data: "ProjectData") -> None:
        """Visa dialog för att välja huvudperson efter första GEDCOM-import.

        Öppnar SelectMainPersonDialog med alla importerade personer.
        Om användaren väljer en person sätts den som main_person_id,
        projektet markeras som ändrat, och diagrammet uppdateras.

        Args:
            project_data: Aktuell projektdata med importerade personer.
        """
        from slaktbusken.ui.dialogs.select_main_person_dialog import (
            SelectMainPersonDialog,
        )

        dialog = SelectMainPersonDialog(
            persons=project_data.persons,
            events=project_data.events,
            parent=self.main_window,
        )

        if dialog.exec() == SelectMainPersonDialog.DialogCode.Accepted:
            selected_id = dialog.selected_person_id
            if selected_id:
                project_data.project.main_person_id = selected_id
                self.project_service.mark_changed()
                self._update_status()
                self._update_diagram_panel()

    def _confirm_discard_changes(self) -> bool:
        """Ask the user to save if the project has unsaved changes.

        Returns:
            True if it's safe to proceed (saved, discarded, or no changes).
            False if the user cancelled.
        """
        if not self.project_service.is_dirty:
            return True

        reply = QMessageBox.question(
            self.main_window,
            "Osparade ändringar",
            "Projektet har osparade ändringar.\nVill du spara innan du fortsätter?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )

        if reply == QMessageBox.StandardButton.Save:
            self.save_project()
            return True
        elif reply == QMessageBox.StandardButton.Discard:
            return True
        else:
            return False

    def _refresh_recent_projects_menu(self) -> None:
        """Refresh the recent projects submenu in the main window."""
        recent = self.app_settings_service.get_recent_projects()
        self.main_window.refresh_recent_projects_menu(recent)

    def _apply_theme(self, theme: str) -> None:
        """Apply the specified theme to the application.

        Args:
            theme: One of "light", "dark", or "system".
        """
        from PySide6.QtGui import QPalette, QColor
        from PySide6.QtCore import Qt

        app = QApplication.instance()
        if app is None:
            return

        # Qt 6.8+ lets the application choose the colour scheme. The native
        # style (Windows 11) draws menus, tabs and combo boxes from the scheme,
        # not from the palette, so palette and scheme must agree.
        hints = app.styleHints()

        def _set_scheme(scheme: Qt.ColorScheme | None) -> None:
            if scheme is None:
                if hasattr(hints, "unsetColorScheme"):
                    hints.unsetColorScheme()
            elif hasattr(hints, "setColorScheme"):
                hints.setColorScheme(scheme)

        if theme == "dark":
            _set_scheme(Qt.ColorScheme.Dark)
            palette = QPalette()
            # Window and base colors
            palette.setColor(QPalette.ColorRole.Window, QColor(53, 53, 53))
            palette.setColor(QPalette.ColorRole.WindowText, QColor(255, 255, 255))
            palette.setColor(QPalette.ColorRole.Base, QColor(35, 35, 35))
            palette.setColor(QPalette.ColorRole.AlternateBase, QColor(53, 53, 53))
            palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(25, 25, 25))
            palette.setColor(QPalette.ColorRole.ToolTipText, QColor(255, 255, 255))
            palette.setColor(QPalette.ColorRole.Text, QColor(255, 255, 255))
            palette.setColor(QPalette.ColorRole.Button, QColor(53, 53, 53))
            palette.setColor(QPalette.ColorRole.ButtonText, QColor(255, 255, 255))
            palette.setColor(QPalette.ColorRole.BrightText, QColor(255, 0, 0))
            palette.setColor(QPalette.ColorRole.Link, QColor(42, 130, 218))
            palette.setColor(QPalette.ColorRole.Highlight, QColor(42, 130, 218))
            palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
            # Disabled state
            palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(127, 127, 127))
            palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(127, 127, 127))
            palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(127, 127, 127))
            app.setPalette(palette)
            app.setStyleSheet("""
                QToolTip { color: #ffffff; background-color: #2a2a2a; border: 1px solid white; }
                QMenuBar { background-color: #353535; color: #ffffff; }
                QMenuBar::item:selected { background-color: #2a82da; }
                QMenu { background-color: #353535; color: #ffffff; border: 1px solid #555555; }
                QMenu::item { padding: 5px 30px 5px 20px; }
                QMenu::item:selected { background-color: #2a82da; }
                QMenu::separator { height: 1px; background: #555555; margin: 4px 10px; }
                QToolBar { background-color: #353535; color: #ffffff; border: none; }
                QToolBar QToolButton { color: #ffffff; }
                QStatusBar { background-color: #353535; color: #ffffff; }
                QTabBar::tab { color: #ffffff; background-color: #353535; padding: 6px 12px; }
                QTabBar::tab:selected { background-color: #454545; }
                QTabBar::tab:!selected { color: #cccccc; background-color: #2a2a2a; }
            """)
        elif theme == "light":
            _set_scheme(Qt.ColorScheme.Light)
            # An empty palette gives back the platform palette for the scheme.
            # style().standardPalette() is the classic beige palette and mixes
            # badly with the native style (white text on grey in dark mode).
            app.setPalette(QPalette())
            app.setStyleSheet("")
        else:
            # System default: follow the operating system's light/dark setting.
            _set_scheme(None)
            app.setPalette(QPalette())
            app.setStyleSheet("")

    def _auto_open_default_project(self) -> None:
        """Auto-open a project on startup based on the configured startup mode.

        Startup modes:
        - "none": Do nothing, start with no project open.
        - "recent": Open the most recently used project.
        - "default_project": Open the designated default project.

        If the chosen project file is missing, shows a notification and
        continues to the normal empty state.
        """
        startup_mode = self.app_settings_service.get_startup_mode()

        if startup_mode == "none":
            return

        if startup_mode == "recent":
            recent = self.app_settings_service.get_recent_projects()
            if not recent:
                return
            target_path = recent[0]
        elif startup_mode == "default_project":
            target_path = self.app_settings_service.get_default_project()
            if target_path is None:
                return
        else:
            return

        p = Path(target_path)
        if p.exists():
            self.main_window.show_progress("Laddar projekt...")
            QApplication.processEvents()
            try:
                self.project_service.open_project(p)
                self.app_settings_service.add_recent_project(target_path)
                self._refresh_recent_projects_menu()
                self._update_status()
                self._reset_person_list_filter()
                self._update_diagram_panel()
                if startup_mode == "default_project":
                    self.main_window.statusBar().showMessage(
                        "Standardprojekt öppnat", 5000
                    )
                else:
                    self.main_window.statusBar().showMessage(
                        "Senaste projekt öppnat", 5000
                    )
                self._show_recovery_message()
            except Exception as e:
                logger.warning("Kunde inte öppna projektet vid start: %s", e)
                if not self._report_open_failure(e):
                    QMessageBox.warning(
                        self.main_window,
                        "Programstart",
                        f"Kunde inte öppna projektet:\n{e}",
                    )
            finally:
                self.main_window.hide_progress()
        else:
            # File missing — notify and continue
            QMessageBox.information(
                self.main_window,
                "Programstart",
                f"Projektet kunde inte hittas:\n{target_path}",
            )
            if startup_mode == "default_project":
                self.app_settings_service.set_default_project(None)

    def _reset_person_list_filter(self) -> None:
        """Reset the applied person list filter (project opened, created, loaded or closed).

        Not called on ordinary refreshes, which keep the Applied_State.
        """
        self.main_window.person_list_panel.reset_filter_model()

    def _update_status(self) -> None:
        """Update the main window status bar with current project state."""
        project_path = self.project_service.project_path
        if project_path is not None:
            project_name = project_path.stem
            self.main_window.update_project_status(
                project_name, self.project_service.is_dirty
            )
        else:
            self.main_window.update_project_status(None)

    def _update_diagram_panel(self) -> None:
        """Uppdatera diagrampanelen och personlistan med aktuell projektdata.

        Sätter projektdata, personbox-konfiguration och aktiv person
        på DiagramPanel så att familjediagrammet renderas korrekt.
        Uppdaterar även personlistan så att den visar alla personer.
        Settings are always read from app-level (not project-level).
        """
        panel = self.main_window.diagram_panel
        app_settings = self.app_settings_service._settings

        if self.project_service.project_path is not None:
            project_data = self.project_service.data
            panel.set_project_folder(self.project_service.project_path.parent)

            # Batch updates to avoid multiple _refresh_diagram() calls.
            # Set data and config without triggering refresh, then refresh once.
            panel._project_data = project_data
            # Clear stale active person if it doesn't exist in new data
            if panel._active_person_id is not None:
                person_ids = {p.id for p in project_data.persons}
                if panel._active_person_id not in person_ids:
                    panel._active_person_id = None

            # Apply app-level visual settings
            panel._person_box_config = app_settings.person_box_config
            panel._diagram_settings = app_settings.diagram_settings
            # Apply background color from settings
            if app_settings.diagram_settings.background_color:
                from PySide6.QtGui import QBrush, QColor
                panel._scene.setBackgroundBrush(QBrush(QColor(app_settings.diagram_settings.background_color)))

            # Set active person to main_person_id if available
            main_person = project_data.project.main_person_id
            if main_person:
                panel._active_person_id = main_person
            elif project_data.persons:
                panel._active_person_id = project_data.persons[0].id

            # Single refresh after all state is configured
            panel._refresh_diagram()

            # Refresh the person list panel with current project data
            self.main_window.person_list_panel.refresh()

            # Apply person list config from app-level
            self.main_window.person_list_panel.apply_person_list_config(
                app_settings.person_list_config
            )
        else:
            panel.set_project_folder(None)
            panel.set_project_data(None)
            # Clear the person list when no project is open
            self.main_window.person_list_panel._display_list = []
            self.main_window.person_list_panel._apply_current_view()



