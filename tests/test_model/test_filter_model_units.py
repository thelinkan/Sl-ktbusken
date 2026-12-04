"""Unit tests for the Qt-free filter model (extend-filter task 1.9).

Validates: Requirements 1.10, 10.13, 23.4, 25.7.
"""

from __future__ import annotations

import dataclasses
import subprocess
import sys

import pytest

from slaktbusken.model.filtering.event_condition import (
    CONDITION_HAS,
    CONDITION_MISSING,
    MAXIMUM_EVENT_CONDITIONS,
    EventCondition,
)
from slaktbusken.model.filtering.filter_model import (
    MAX_DESCRIPTION_LENGTH,
    NEUTRAL_OPTION,
    TABS,
    DnaClusterSettings,
    EventsPlacesSettings,
    FilterModel,
    GeneralSettings,
    RelationshipSettings,
    ResearchSettings,
    truncate_description,
)

LONG = "x" * 500


def _all_descriptions(model: FilterModel) -> list[str]:
    return [c.description for c in model.active_conditions()]


# --- Description length -------------------------------------------------


def test_description_length_with_very_long_text_values():
    model = FilterModel()
    g = model.general
    g.given = g.surname = g.birth_surname = g.title = g.occupation = g.notes = LONG
    model.dna_clusters.cluster_name = LONG
    model.dna_clusters.dna_match_person_id = LONG
    model.events_places.place_id = LONG
    model.relationships.ancestor_filter.person_id = LONG
    model.relationships.descendant_filter.person_id = LONG
    descriptions = _all_descriptions(model)
    assert len(descriptions) == 11
    assert all(len(d) <= MAX_DESCRIPTION_LENGTH for d in descriptions)
    assert all(d.endswith("…") for d in descriptions)


def test_description_length_with_long_event_condition():
    model = FilterModel()
    model.events_places.conditions.append(
        EventCondition(
            event_type="death",
            date_from=LONG,
            date_to=LONG,
            place_option="specific",
            place_id=LONG,
            cause_of_death_option="specific",
            cause_of_death_text=LONG,
        )
    )
    (condition,) = model.active_conditions()
    assert len(condition.description) == MAX_DESCRIPTION_LENGTH


def test_truncate_description_boundaries():
    exact = "a" * MAX_DESCRIPTION_LENGTH
    assert truncate_description(exact) == exact
    assert len(truncate_description(exact + "a")) == MAX_DESCRIPTION_LENGTH
    assert truncate_description("") == ""


# --- Event_Condition ----------------------------------------------------


def test_new_event_condition_is_active_immediately():
    model = FilterModel()
    assert model.events_places.add_condition() is True
    assert model.total_count() == 1
    assert model.tab_count("events_places") == 1
    assert model.active_conditions()[0].description


def test_add_condition_stops_at_maximum():
    settings = EventsPlacesSettings()
    for _ in range(MAXIMUM_EVENT_CONDITIONS):
        assert settings.add_condition() is True
    assert settings.add_condition() is False
    assert len(settings.conditions) == MAXIMUM_EVENT_CONDITIONS


def test_hidden_subsettings_ignored_in_description():
    base = EventCondition(condition_type=CONDITION_MISSING, event_type="birth")
    noisy = EventCondition(
        condition_type=CONDITION_MISSING,
        event_type="birth",
        date_from="1800",
        date_to="1900",
        place_option="specific",
        place_id="P1",
        source_option="has",
        cause_of_death_option="specific",
        cause_of_death_text="cancer",
    )
    assert noisy.description() == base.description()

    # Cause of death hidden for Has with a non-Death event type.
    has_birth = EventCondition(condition_type=CONDITION_HAS, event_type="birth")
    has_birth_noisy = dataclasses.replace(
        has_birth, cause_of_death_option="specific", cause_of_death_text="cancer"
    )
    assert has_birth_noisy.description() == has_birth.description()
    assert "cancer" not in has_birth_noisy.description()


# --- clone() ------------------------------------------------------------


def test_clone_is_independent_deep_copy():
    model = FilterModel()
    model.general.given = "Anna"
    model.events_places.add_condition()
    model.relationships.ancestor_filter.person_id = "I1"
    clone = model.clone()
    assert clone == model

    clone.general.given = "Bo"
    clone.events_places.conditions[0].event_type = "death"
    clone.events_places.add_condition()
    clone.relationships.ancestor_filter.person_id = "I2"
    clone.relationships.ancestor_filter.include_adoptive = True

    assert model.general.given == "Anna"
    assert model.events_places.conditions[0].event_type == "all"
    assert len(model.events_places.conditions) == 1
    assert model.relationships.ancestor_filter.person_id == "I1"
    assert model.relationships.ancestor_filter.include_adoptive is False
    assert clone.events_places.conditions[0] is not model.events_places.conditions[0]
    assert clone.relationships.ancestor_filter is not model.relationships.ancestor_filter


def test_clone_reset_closures_act_on_the_clone_only():
    model = FilterModel()
    model.general.given = "Anna"
    model.events_places.add_condition()
    clone = model.clone()
    for condition in clone.active_conditions():
        condition.reset()
    assert clone.total_count() == 0
    assert model.total_count() == 2


# --- Removing one condition ---------------------------------------------


def test_removing_one_condition_keeps_the_others():
    settings = EventsPlacesSettings()
    for event_type in ("birth", "death", "marriage"):
        settings.conditions.append(EventCondition(event_type=event_type))
    first, second, third = settings.conditions
    settings.active_conditions()[1].reset()
    assert settings.conditions == [first, third]
    assert settings.conditions[0] is first and settings.conditions[1] is third


def test_identical_conditions_reset_removes_only_the_matching_instance():
    settings = EventsPlacesSettings()
    settings.add_condition()
    settings.add_condition()
    a, b = settings.conditions
    settings.active_conditions()[1].reset()
    assert len(settings.conditions) == 1
    assert settings.conditions[0] is a
    assert all(c is not b for c in settings.conditions)


def test_remove_condition_by_index_keeps_others():
    settings = EventsPlacesSettings()
    for event_type in ("birth", "death", "marriage"):
        settings.conditions.append(EventCondition(event_type=event_type))
    settings.remove_condition(1)
    assert [c.event_type for c in settings.conditions] == ["birth", "marriage"]


# --- Adding a setting keeps existing values (Requirement 1.10) ----------


def _make_active(settings: object) -> None:
    """Move every field of a settings object away from neutral."""
    values = {
        GeneralSettings: dict(
            given="a", surname="b", birth_surname="c", gender="M", title="d",
            occupation="e", notes="f",
        ),
        RelationshipSettings: dict(
            biological_parents="missing", children="has", partners="has", siblings="has",
        ),
        DnaClusterSettings: dict(
            profile_existence="has", dna_match_person_id="I1", cluster_name="k"
        ),
        ResearchSettings: dict(cases="has", status="open", actions="pending"),
    }[type(settings)]
    for name, value in values.items():
        setattr(settings, name, value)


@pytest.mark.parametrize(
    "cls", [GeneralSettings, RelationshipSettings, DnaClusterSettings, ResearchSettings]
)
def test_each_settings_class_is_self_contained(cls):
    settings = cls()
    assert settings.active_conditions() == []
    _make_active(settings)
    conditions = settings.active_conditions()
    # One condition per field (person filters excluded; they are inactive here).\n    assert len(conditions) == len(dataclasses.fields(settings)) - (\n        2 if cls is RelationshipSettings else 0\n    )
    assert len({c.key for c in conditions}) == len(conditions)

    # Resetting a single condition restores only its own setting.
    before = dataclasses.asdict(settings)
    conditions[0].reset()
    after = dataclasses.asdict(settings)
    changed = [k for k in before if before[k] != after[k]]
    assert len(changed) == 1
    assert len(settings.active_conditions()) == len(conditions) - 1

    settings.reset()
    assert settings.active_conditions() == []
    assert settings == cls()


def test_relationship_person_filters_count_and_reset_independently():
    settings = RelationshipSettings()
    settings.ancestor_filter.person_id = "I1"
    settings.ancestor_filter.include_foster = True
    settings.descendant_filter.person_id = "I2"
    conditions = settings.active_conditions()
    assert len(conditions) == 2
    conditions[0].reset()
    assert settings.ancestor_filter.person_id is None
    assert settings.ancestor_filter.include_foster is False
    assert settings.descendant_filter.person_id == "I2"


def test_every_tab_setting_contributes_to_the_total():
    model = FilterModel()
    _make_active(model.general)
    _make_active(model.relationships)
    _make_active(model.dna_clusters)
    _make_active(model.research)
    model.events_places.place_id = "P1"
    model.events_places.add_condition()
    model.relationships.ancestor_filter.person_id = "I1"
    model.relationships.descendant_filter.person_id = "I2"
    expected = {
        "general": 7,
        "events_places": 2,
        "relationships": 6,
        "dna_clusters": 3,
        "research": 3,
    }
    for tab in TABS:
        assert model.tab_count(tab) == expected[tab]
    assert model.total_count() == sum(expected.values())
    model.reset_all()
    assert model.total_count() == 0
    assert model == FilterModel()


# --- Neutral_State sentinels --------------------------------------------


@pytest.mark.parametrize("value", ["", " ", "   ", "\t\n"])
def test_blank_text_is_neutral(value):
    model = FilterModel()
    model.general.given = value
    model.general.notes = value
    model.dna_clusters.cluster_name = value
    assert model.total_count() == 0


def test_text_value_is_stripped_in_description():
    model = FilterModel()
    model.general.given = "  Anna  "
    (condition,) = model.active_conditions()
    assert condition.description.endswith(": Anna")


def test_all_option_is_neutral_and_none_selection_is_neutral():
    model = FilterModel()
    model.general.gender = "all"
    model.relationships.children = NEUTRAL_OPTION
    model.research.status = "all"
    model.dna_clusters.profile_existence = "all"
    model.events_places.place_id = None
    model.dna_clusters.dna_match_person_id = None
    model.relationships.ancestor_filter.person_id = None
    assert model.total_count() == 0


def test_include_checkboxes_alone_do_not_activate_person_filters():
    model = FilterModel()
    model.relationships.ancestor_filter.include_adoptive = True
    model.relationships.descendant_filter.include_foster = True
    assert model.total_count() == 0


# --- Qt isolation -------------------------------------------------------


def test_filtering_package_imports_no_qt():
    code = (
        "import importlib, pkgutil, sys\n"
        "import slaktbusken.model.filtering as pkg\n"
        "for m in pkgutil.iter_modules(pkg.__path__):\n"
        "    importlib.import_module('slaktbusken.model.filtering.' + m.name)\n"
        "qt = sorted(n for n in sys.modules if n.split('.')[0] in "
        "('PySide6', 'PyQt5', 'PyQt6', 'PySide2', 'shiboken6'))\n"
        "print('QT_MODULES=' + ','.join(qt))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert "QT_MODULES=\n" in result.stdout + "\n", result.stdout


def test_siblings_descriptions_use_siblings_labels():
    expected = {
        "has_biological": "Har biologiska",
        "has": "Har biologiska, adoptiv och/eller foster",
        "missing": "Saknar",
    }
    for key, label in expected.items():
        model = FilterModel()
        model.relationships.siblings = key
        (condition,) = model.active_conditions()
        assert condition.description == f"Syskon: {label}"


def test_children_and_partners_descriptions_keep_has_missing_labels():
    model = FilterModel()
    model.relationships.children = "has"
    model.relationships.partners = "missing"
    assert [c.description for c in model.active_conditions()] == [
        "Barn: Har",
        "Partner: Saknar",
    ]
