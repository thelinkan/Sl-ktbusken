"""Read/write project settings JSON file.

This module handles persistence of project-level settings including
person box configuration, diagram display settings, and UI state.
Settings are stored as a human-readable JSON file (UTF-8, indented)
in the project folder.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class PersonBoxConfig:
    """Configuration for which fields are shown in diagram person boxes.

    Each boolean flag controls visibility of the corresponding content
    field in person box rendering. Default for new projects enables
    all enhanced fields; users can toggle them off in settings.

    Attributes:
        name: Show the person's display name.
        birth_date: Show the birth date.
        birth_place: Show the birth place.
        death_date: Show the death date.
        death_place: Show the death place.
        marriage_date: Show the marriage date.
        marriage_place: Show the marriage place.
        occupation: Show the person's occupation.
        photo: Show the profile photo.
        dna_info: Show DNA cluster/match indicators.
        notes: Show research notes excerpt.
        cause_of_death: Show the cause of death field.
        clusters: Show DNA cluster names on the card.
        research: Show a compact research indicator (independent of the person
            list research column).
        merge_candidates: Show the merge-candidate (duplicate) indicator;
            defaults to enabled when the key is missing from a settings file.
    """

    name: bool = True
    birth_date: bool = True
    birth_place: bool = True
    death_date: bool = True
    death_place: bool = True
    marriage_date: bool = False
    marriage_place: bool = False
    occupation: bool = False
    photo: bool = True
    dna_info: bool = True
    notes: bool = False
    cause_of_death: bool = True
    clusters: bool = True
    age: bool = True
    research: bool = True
    merge_candidates: bool = True


@dataclass
class DiagramSettings:
    """Settings controlling diagram view depth limits.

    Attributes:
        ancestry_depth: Number of ancestor generations to display (1-30).
        descendants_depth: Number of descendant generations to display (1-30).
        ancestry_compact: Use compact layout for ancestry view.
        background_color: Background color for the diagram canvas (hex string).
        parentage_show_level: Which parent set the diagram draws by default,
            one of "biological", "non_biological", or "all".
        parentage_badge: Paint a "foster"/"adoptiv" badge on non-biological
            connection lines.
        parentage_fallback: When showing biological parents and a child has
            none, fall back to drawing its non-biological parents.
        lineage_colors: Color person-box borders by which of the main
            person's ancestor lines the person descends from.
    """

    ancestry_depth: int = 4
    descendants_depth: int = 4
    ancestry_compact: bool = False
    background_color: str = "#f0f0f0"
    parentage_show_level: str = "biological"
    parentage_badge: bool = False
    parentage_fallback: bool = True
    lineage_colors: bool = False


@dataclass
class UiState:
    """Optional UI state for restoring window layout on reopen.

    All fields are optional. When None, the application uses its own
    defaults for window sizing and layout.

    Attributes:
        window_width: Last known window width in pixels.
        window_height: Last known window height in pixels.
        splitter_position: Last known splitter position in pixels.
        last_view: Last active diagram view type.
    """

    window_width: Optional[int] = None
    window_height: Optional[int] = None
    splitter_position: Optional[int] = None
    last_view: Optional[str] = None


VALID_PAPER_SIZES = ("A4", "A3", "A5")


@dataclass
class PersonListConfig:
    """Configuration for which columns/icons are visible in the person list.

    Attributes:
        sex: Show the sex/gender icon.
        relation: Show the relation indicator (ancestor/descendant).
        multiple_names: Show the multiple names icon.
        birth_date: Show birth date.
        birth_place: Show birth place.
        death_date: Show death date.
        death_place: Show death place.
        title: Show title column.
        occupation: Show occupation column.
        clusters: Show cluster column.
        dna: Show DNA column.
        research: Show the research cases column ("Forskningsärenden").
    """

    sex: bool = True
    relation: bool = True
    multiple_names: bool = True
    birth_date: bool = True
    birth_place: bool = True
    death_date: bool = True
    death_place: bool = True
    title: bool = True
    occupation: bool = True
    clusters: bool = True
    dna: bool = True
    research: bool = True


@dataclass
class AgeCheckThreshold:
    """Tröskelvärden för en ålderskontroll, separerade per kön."""

    enabled: bool = True
    male: int = 0
    female: int = 0


@dataclass
class AgeCheckConfig:
    """Konfiguration för alla ålderskontroller."""

    master_enabled: bool = True
    max_age: AgeCheckThreshold = field(
        default_factory=lambda: AgeCheckThreshold(True, 130, 130)
    )
    max_age_at_baptism: AgeCheckThreshold = field(
        default_factory=lambda: AgeCheckThreshold(True, 1, 1)
    )
    min_age_at_marriage: AgeCheckThreshold = field(
        default_factory=lambda: AgeCheckThreshold(True, 12, 12)
    )
    max_age_at_marriage: AgeCheckThreshold = field(
        default_factory=lambda: AgeCheckThreshold(True, 110, 110)
    )
    max_partner_age_diff: int = 50
    max_partner_age_diff_enabled: bool = True
    min_age_at_childbirth: AgeCheckThreshold = field(
        default_factory=lambda: AgeCheckThreshold(True, 12, 12)
    )
    max_age_at_childbirth: AgeCheckThreshold = field(
        default_factory=lambda: AgeCheckThreshold(True, 80, 60)
    )
    min_days_between_births: int = 240
    min_days_between_births_enabled: bool = True
    max_days_death_to_burial: AgeCheckThreshold = field(
        default_factory=lambda: AgeCheckThreshold(True, 365, 365)
    )


@dataclass
class LogicCheckConfig:
    """Konfiguration för logiska/strukturella kontroller."""

    reasonable_dates: bool = True
    no_event_before_birth: bool = True
    burial_not_before_death: bool = True
    only_burial_after_death: bool = True
    no_own_events_after_death: bool = True
    birth_not_after_parent_death: bool = True
    no_event_before_parent_birth: bool = True
    no_incest: bool = True
    must_have_relations: bool = True
    no_ancestor_cycle: bool = True
    media_files_exist: bool = True
    valid_swedish_calendar: bool = True
    connected_to_main_person: bool = True
    residence_coverage_gaps: bool = True
    residence_open_endpoints: bool = True
    residence_timeline_gaps: bool = True


@dataclass
class PersonCheckConfig:
    """Samlad konfiguration för alla personkontroller."""

    age_checks: AgeCheckConfig = field(default_factory=AgeCheckConfig)
    logic_checks: LogicCheckConfig = field(default_factory=LogicCheckConfig)


@dataclass
class ProjectSettings:
    """Container for all project-level settings.

    Attributes:
        person_box_config: Configuration for person box content fields.
        diagram_settings: Diagram view depth settings.
        person_list_config: Configuration for person list columns/icons.
        ui_state: Optional saved UI layout state.
        report_paper_size: Paper size for report generation (A4, A3, or A5).
        person_check_config: Configuration for person validation checks.
    """

    person_box_config: PersonBoxConfig = field(default_factory=PersonBoxConfig)
    diagram_settings: DiagramSettings = field(default_factory=DiagramSettings)
    person_list_config: PersonListConfig = field(default_factory=PersonListConfig)
    ui_state: UiState = field(default_factory=UiState)
    report_paper_size: str = "A4"
    person_check_config: PersonCheckConfig = field(default_factory=PersonCheckConfig)


def create_default_settings() -> ProjectSettings:
    """Create a new ProjectSettings instance with default values.

    Returns a settings object suitable for new projects, with name,
    birth_date, and death_date enabled in person box config, ancestry
    and descendants depth set to 4, and no saved UI state.

    Returns:
        A ProjectSettings instance with all default values.
    """
    return ProjectSettings()


def read_settings(path: Path) -> ProjectSettings:
    """Read project settings from a JSON file.

    If the file does not exist, returns default settings. Handles
    partial data gracefully by merging with defaults so that new
    fields added in future versions get their default values.

    Args:
        path: Path to the settings JSON file.

    Returns:
        A ProjectSettings instance populated from file data, or
        defaults if the file is missing.

    Raises:
        OSError: If the file exists but cannot be read due to a
            file system error (permission denied, I/O error, etc.).
        json.JSONDecodeError: If the file contains invalid JSON.
    """
    if not path.exists():
        logger.info("Settings file not found at %s, using defaults.", path)
        return create_default_settings()

    data = json.loads(path.read_text(encoding="utf-8"))
    return _deserialize_settings(data)


def write_settings(settings: ProjectSettings, path: Path) -> None:
    """Serialize and write project settings to a JSON file.

    Writes UTF-8 encoded JSON with 2-space indentation for
    human readability. Creates parent directories if they do
    not exist.

    Args:
        settings: The ProjectSettings instance to persist.
        path: Path where the settings JSON file will be written.

    Raises:
        OSError: If the file cannot be written due to a file system
            error (permission denied, disk full, read-only, etc.).
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    data = _serialize_settings(settings)
    json_str = json.dumps(data, indent=2, ensure_ascii=False)
    path.write_text(json_str + "\n", encoding="utf-8")


def _serialize_settings(settings: ProjectSettings) -> dict:
    """Convert a ProjectSettings instance to a JSON-compatible dict.

    Args:
        settings: The settings to serialize.

    Returns:
        A nested dictionary ready for JSON serialization.
    """
    return asdict(settings)


def _deserialize_settings(data: dict) -> ProjectSettings:
    """Reconstruct a ProjectSettings instance from raw dict data.

    Handles missing keys gracefully by falling back to defaults,
    making the format forward-compatible when new fields are added.

    Args:
        data: Dictionary parsed from the settings JSON file.

    Returns:
        A fully populated ProjectSettings instance.
    """
    person_box_data = data.get("person_box_config", {})
    diagram_data = data.get("diagram_settings", {})
    ui_state_data = data.get("ui_state", {})

    person_box_config = PersonBoxConfig(
        name=person_box_data.get("name", True),
        birth_date=person_box_data.get("birth_date", True),
        birth_place=person_box_data.get("birth_place", True),
        death_date=person_box_data.get("death_date", True),
        death_place=person_box_data.get("death_place", True),
        marriage_date=person_box_data.get("marriage_date", False),
        marriage_place=person_box_data.get("marriage_place", False),
        occupation=person_box_data.get("occupation", False),
        photo=person_box_data.get("photo", True),
        dna_info=person_box_data.get("dna_info", True),
        notes=person_box_data.get("notes", False),
        cause_of_death=person_box_data.get("cause_of_death", True),
        clusters=person_box_data.get("clusters", True),
        age=person_box_data.get("age", True),
        research=person_box_data.get("research", True),
        merge_candidates=person_box_data.get("merge_candidates", True),
    )

    diagram_settings = DiagramSettings(
        ancestry_depth=diagram_data.get("ancestry_depth", 4),
        descendants_depth=diagram_data.get("descendants_depth", 4),
        ancestry_compact=diagram_data.get("ancestry_compact", False),
        background_color=diagram_data.get("background_color", "#f0f0f0"),
        parentage_show_level=diagram_data.get("parentage_show_level", "biological"),
        parentage_badge=diagram_data.get("parentage_badge", False),
        parentage_fallback=diagram_data.get("parentage_fallback", True),
        lineage_colors=diagram_data.get("lineage_colors", False),
    )

    person_list_data = data.get("person_list_config", {})
    person_list_config = PersonListConfig(
        sex=person_list_data.get("sex", True),
        relation=person_list_data.get("relation", True),
        multiple_names=person_list_data.get("multiple_names", True),
        birth_date=person_list_data.get("birth_date", True),
        birth_place=person_list_data.get("birth_place", True),
        death_date=person_list_data.get("death_date", True),
        death_place=person_list_data.get("death_place", True),
        title=person_list_data.get("title", True),
        occupation=person_list_data.get("occupation", True),
        clusters=person_list_data.get("clusters", True),
        dna=person_list_data.get("dna", True),
        research=person_list_data.get("research", True),
    )

    ui_state = UiState(
        window_width=ui_state_data.get("window_width"),
        window_height=ui_state_data.get("window_height"),
        splitter_position=ui_state_data.get("splitter_position"),
        last_view=ui_state_data.get("last_view"),
    )

    raw_paper_size = data.get("report_paper_size", "A4")
    report_paper_size = raw_paper_size if raw_paper_size in VALID_PAPER_SIZES else "A4"

    # Person check config deserialization with fallback to defaults
    pcc_data = data.get("person_check_config", {})
    age_data = pcc_data.get("age_checks", {})
    logic_data = pcc_data.get("logic_checks", {})

    def _deserialize_threshold(
        d: dict, default: AgeCheckThreshold
    ) -> AgeCheckThreshold:
        return AgeCheckThreshold(
            enabled=d.get("enabled", default.enabled),
            male=d.get("male", default.male),
            female=d.get("female", default.female),
        )

    defaults = AgeCheckConfig()
    age_checks = AgeCheckConfig(
        master_enabled=age_data.get("master_enabled", defaults.master_enabled),
        max_age=_deserialize_threshold(
            age_data.get("max_age", {}), defaults.max_age
        ),
        max_age_at_baptism=_deserialize_threshold(
            age_data.get("max_age_at_baptism", {}), defaults.max_age_at_baptism
        ),
        min_age_at_marriage=_deserialize_threshold(
            age_data.get("min_age_at_marriage", {}), defaults.min_age_at_marriage
        ),
        max_age_at_marriage=_deserialize_threshold(
            age_data.get("max_age_at_marriage", {}), defaults.max_age_at_marriage
        ),
        max_partner_age_diff=age_data.get(
            "max_partner_age_diff", defaults.max_partner_age_diff
        ),
        max_partner_age_diff_enabled=age_data.get(
            "max_partner_age_diff_enabled", defaults.max_partner_age_diff_enabled
        ),
        min_age_at_childbirth=_deserialize_threshold(
            age_data.get("min_age_at_childbirth", {}),
            defaults.min_age_at_childbirth,
        ),
        max_age_at_childbirth=_deserialize_threshold(
            age_data.get("max_age_at_childbirth", {}),
            defaults.max_age_at_childbirth,
        ),
        min_days_between_births=age_data.get(
            "min_days_between_births", defaults.min_days_between_births
        ),
        min_days_between_births_enabled=age_data.get(
            "min_days_between_births_enabled",
            defaults.min_days_between_births_enabled,
        ),
        max_days_death_to_burial=_deserialize_threshold(
            age_data.get("max_days_death_to_burial", {}),
            defaults.max_days_death_to_burial,
        ),
    )

    logic_defaults = LogicCheckConfig()
    logic_checks = LogicCheckConfig(
        reasonable_dates=logic_data.get(
            "reasonable_dates", logic_defaults.reasonable_dates
        ),
        no_event_before_birth=logic_data.get(
            "no_event_before_birth", logic_defaults.no_event_before_birth
        ),
        burial_not_before_death=logic_data.get(
            "burial_not_before_death", logic_defaults.burial_not_before_death
        ),
        only_burial_after_death=logic_data.get(
            "only_burial_after_death", logic_defaults.only_burial_after_death
        ),
        no_own_events_after_death=logic_data.get(
            "no_own_events_after_death", logic_defaults.no_own_events_after_death
        ),
        birth_not_after_parent_death=logic_data.get(
            "birth_not_after_parent_death",
            logic_defaults.birth_not_after_parent_death,
        ),
        no_event_before_parent_birth=logic_data.get(
            "no_event_before_parent_birth",
            logic_defaults.no_event_before_parent_birth,
        ),
        no_incest=logic_data.get("no_incest", logic_defaults.no_incest),
        must_have_relations=logic_data.get(
            "must_have_relations", logic_defaults.must_have_relations
        ),
        no_ancestor_cycle=logic_data.get(
            "no_ancestor_cycle", logic_defaults.no_ancestor_cycle
        ),
        media_files_exist=logic_data.get(
            "media_files_exist", logic_defaults.media_files_exist
        ),
        valid_swedish_calendar=logic_data.get(
            "valid_swedish_calendar", logic_defaults.valid_swedish_calendar
        ),
        connected_to_main_person=logic_data.get(
            "connected_to_main_person", logic_defaults.connected_to_main_person
        ),
        residence_coverage_gaps=logic_data.get(
            "residence_coverage_gaps", logic_defaults.residence_coverage_gaps
        ),
        residence_open_endpoints=logic_data.get(
            "residence_open_endpoints", logic_defaults.residence_open_endpoints
        ),
        residence_timeline_gaps=logic_data.get(
            "residence_timeline_gaps", logic_defaults.residence_timeline_gaps
        ),
    )

    person_check_config = PersonCheckConfig(
        age_checks=age_checks,
        logic_checks=logic_checks,
    )

    return ProjectSettings(
        person_box_config=person_box_config,
        diagram_settings=diagram_settings,
        person_list_config=person_list_config,
        ui_state=ui_state,
        report_paper_size=report_paper_size,
        person_check_config=person_check_config,
    )
