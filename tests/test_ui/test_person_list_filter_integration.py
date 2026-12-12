"""Person list integration with the FilterModel and the Filter_Dialog (task 12.3).

Builds a real ``PersonListPanel`` over a real ``ProjectData`` and drives the
real ``FilterDialog`` through the panel's filter button handler.

**Validates: Requirements 6, 20.2, 20.3, 20.4, 20.5, 20.8, 20.9, 20.10, 22.1,
22.2, 22.3, 22.4, 25.8, 25.9**
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton
from slaktbusken.ui.dialogs.filter_dialog.sidebar import SidebarEntryLabel

from slaktbusken.model.filtering.filter_evaluator import FilterEvaluator
from slaktbusken.model.filtering.filter_model import TAB_GENERAL, FilterModel
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData
from slaktbusken.persistence.app_settings_io import AppSettings, AppSettingsService
from slaktbusken.ui.main_window import MainWindow
from slaktbusken.ui.person_list_panel import PersonListPanel

TOGGLE_FILTERED = "Visa filtrerade"
TOGGLE_ALL = "Visa alla"
BUTTON_PLAIN = "Filter..."
BUTTON_ACTIVE = "Filter... ✓"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _person(pid: str, given: str, surname: str = "Test") -> Person:
    return Person(id=pid, sex="M", names=[Name(type="birth", given=given, surname=surname)])


def _data() -> ProjectData:
    data = ProjectData()
    data.persons = [
        _person("p1", "Anna"),
        _person("p2", "Bo"),
        _person("p3", "Hannah"),
        _person("p4", "Carl"),
    ]
    data.places = [
        Place(id="pl1", type="parish", name="Alingsås"),
        Place(id="pl2", type="parish", name="Borås"),
    ]
    return data


def _given_model(text: str = "ann") -> FilterModel:
    model = FilterModel()
    model.general.given = text
    return model


class _Panel:
    """A panel plus everything the tests need to observe it."""

    def __init__(self, tmp_path, data: ProjectData) -> None:
        service = AppSettingsService()
        service.SETTINGS_PATH = tmp_path / "app_settings.json"
        service._settings = AppSettings()
        self.project_service = SimpleNamespace(
            data=data,
            project_path=None,
            add_merge_listener=lambda fn: (lambda: None),
        )
        app = SimpleNamespace(app_settings_service=service, project_service=self.project_service)
        self.data = data
        self.panel = PersonListPanel(app)
        self.counts: list[tuple[int, object]] = []
        self.panel.person_count_changed.connect(lambda t, f: self.counts.append((t, f)))
        self.panel.refresh()
        self.counts.clear()

    # -- observation helpers ------------------------------------------------

    def shown_ids(self) -> list[str]:
        from PySide6.QtCore import Qt

        tree = self.panel._tree_widget
        return [
            tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
            for i in range(tree.topLevelItemCount())
        ]

    def label_text(self) -> str:
        """The status bar text MainWindow would show for the last counter signal."""
        stub = SimpleNamespace(_person_count_label=QLabel())
        total, filtered = self.counts[-1]
        MainWindow.update_person_count(stub, total, filtered)
        return stub._person_count_label.text()


@pytest.fixture
def ctx(qapp, tmp_path):
    return _Panel(tmp_path, _data())


@pytest.fixture
def spy():
    with patch.object(FilterEvaluator, "evaluate", wraps=FilterEvaluator.evaluate) as mock:
        yield mock


def _open_dialog(ctx: _Panel):
    ctx.panel._on_filter_button_clicked()
    return ctx.panel._filter_dialog


def _type_given(dialog, text: str) -> None:
    edit = dialog._tabs[TAB_GENERAL]._edits["given"]
    edit.clear()
    edit.textEdited.emit("")  # keep model in step with clear()
    QTest.keyClicks(edit, text)


# ---------------------------------------------------------------------------
# Button text, counter, toggle, no clear-all
# ---------------------------------------------------------------------------


def test_button_text_without_and_with_filter_has_no_count(ctx) -> None:
    assert ctx.panel._filter_button.text() == BUTTON_PLAIN
    ctx.panel.apply_filter_model(_given_model())
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE
    # several conditions still give no count in the text
    model = _given_model()
    model.general.surname = "Test"
    model.general.title = "Dr"
    ctx.panel.apply_filter_model(model)
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE
    ctx.panel.apply_filter_model(FilterModel())
    assert ctx.panel._filter_button.text() == BUTTON_PLAIN


def test_counter_in_both_views(ctx) -> None:
    ctx.panel.refresh()
    assert ctx.counts[-1] == (4, None)
    assert ctx.label_text() == "Antal personer: 4"

    ctx.panel.apply_filter_model(_given_model())
    assert ctx.counts[-1] == (4, 2)
    assert ctx.label_text() == "Antal personer: 4 (2)"

    ctx.panel._toggle_button.setChecked(False)
    assert ctx.counts[-1] == (4, None)
    assert ctx.label_text() == "Antal personer: 4"

    ctx.panel._toggle_button.setChecked(True)
    assert ctx.label_text() == "Antal personer: 4 (2)"


def test_toggle_texts_unchanged(ctx) -> None:
    toggle = ctx.panel._toggle_button
    assert toggle.text() == TOGGLE_FILTERED
    ctx.panel.apply_filter_model(_given_model())
    assert toggle.text() == TOGGLE_ALL
    toggle.setChecked(False)
    assert toggle.text() == TOGGLE_FILTERED


def test_no_clear_all_button_in_panel(ctx) -> None:
    texts = {b.text() for b in ctx.panel.findChildren(QPushButton)}
    assert {TOGGLE_FILTERED, BUTTON_PLAIN} <= texts
    assert not [t for t in texts if "rensa" in t.lower() or "clear" in t.lower() or "ta bort" in t.lower()]
    assert len(ctx.panel.findChildren(QPushButton)) == 2


def test_show_all_keeps_model_and_show_filtered_returns(ctx) -> None:
    ctx.panel.apply_filter_model(_given_model())
    assert sorted(ctx.shown_ids()) == ["p1", "p3"]

    ctx.panel._toggle_button.setChecked(False)
    assert sorted(ctx.shown_ids()) == ["p1", "p2", "p3", "p4"]
    assert ctx.panel._applied_filter_model.general.given == "ann"
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE

    ctx.panel._toggle_button.setChecked(True)
    assert sorted(ctx.shown_ids()) == ["p1", "p3"]


def test_apply_in_all_view_switches_to_filtered_view(ctx) -> None:
    assert ctx.panel._showing_filtered is False
    ctx.panel.apply_filter_model(_given_model())
    assert ctx.panel._showing_filtered is True
    assert ctx.panel._toggle_button.isChecked()
    assert sorted(ctx.shown_ids()) == ["p1", "p3"]


# ---------------------------------------------------------------------------
# Evaluation counts (22.1 - 22.4)
# ---------------------------------------------------------------------------


def test_one_evaluation_per_apply_in_all_view(ctx, spy) -> None:
    ctx.panel.apply_filter_model(_given_model())
    assert spy.call_count == 1


def test_one_evaluation_per_apply_in_filtered_view(ctx, spy) -> None:
    ctx.panel.apply_filter_model(_given_model())
    spy.reset_mock()
    ctx.panel.apply_filter_model(_given_model("bo"))
    assert spy.call_count == 1
    assert ctx.shown_ids() == ["p2"]


def test_one_evaluation_per_switch_to_filtered_view(ctx, spy) -> None:
    ctx.panel.apply_filter_model(_given_model())
    ctx.panel._toggle_button.setChecked(False)
    spy.reset_mock()
    ctx.panel._toggle_button.setChecked(True)
    assert spy.call_count == 1


def test_no_evaluation_when_switching_to_all_view(ctx, spy) -> None:
    ctx.panel.apply_filter_model(_given_model())
    spy.reset_mock()
    ctx.panel._toggle_button.setChecked(False)
    assert spy.call_count == 0


def test_one_evaluation_per_data_change_in_filtered_view(ctx, spy) -> None:
    ctx.panel.apply_filter_model(_given_model())
    spy.reset_mock()
    ctx.data.persons.append(_person("p5", "Annika"))
    ctx.panel.refresh()
    assert spy.call_count == 1


def test_no_evaluation_on_data_change_in_all_view(ctx, spy) -> None:
    ctx.panel.apply_filter_model(_given_model())
    ctx.panel._toggle_button.setChecked(False)
    spy.reset_mock()
    ctx.panel.refresh()
    assert spy.call_count == 0


def test_zero_evaluations_while_dialog_is_edited(ctx, spy) -> None:
    ctx.panel.apply_filter_model(_given_model())
    spy.reset_mock()
    ctx.counts.clear()
    before = ctx.shown_ids()
    dialog = _open_dialog(ctx)
    _type_given(dialog, "bo")
    dialog._tab_widget.setCurrentIndex(2)
    dialog._tab_widget.setCurrentIndex(0)
    assert spy.call_count == 0
    assert ctx.shown_ids() == before
    assert ctx.counts == []
    assert ctx.panel._applied_filter_model.general.given == "ann"


# ---------------------------------------------------------------------------
# Unsaved data (20.9, 25.8, 25.9)
# ---------------------------------------------------------------------------


def test_filter_reflects_unsaved_person_added_in_memory(ctx) -> None:
    ctx.panel.apply_filter_model(_given_model())
    assert sorted(ctx.shown_ids()) == ["p1", "p3"]
    ctx.data.persons.append(_person("p5", "Annika"))
    ctx.panel.refresh()
    assert sorted(ctx.shown_ids()) == ["p1", "p3", "p5"]
    assert ctx.label_text() == "Antal personer: 5 (3)"
    # an in-memory rename is seen without saving
    ctx.data.persons[1].names[0].given = "Annabo"
    ctx.panel.refresh()
    assert sorted(ctx.shown_ids()) == ["p1", "p2", "p3", "p5"]


def test_filter_on_unsaved_event_data_after_edit(qapp, tmp_path) -> None:
    from slaktbusken.model.event import Event, Participant

    data = _data()
    ctx = _Panel(tmp_path, data)
    model = FilterModel()
    model.events_places.conditions.append(_birth_condition())
    ctx.panel.apply_filter_model(model)
    assert ctx.shown_ids() == []
    data.events.append(Event(id="e1", type="birth", participants=[Participant("p2", "child")]))
    ctx.panel.refresh()
    assert ctx.shown_ids() == ["p2"]


def _birth_condition():
    from slaktbusken.model.filtering.event_condition import EventCondition

    return EventCondition(event_type="birth")


# ---------------------------------------------------------------------------
# DNA-match and source actions apply a FilterModel (Requirements 18.17-18.20)
# ---------------------------------------------------------------------------


def _add_dna(data: ProjectData) -> None:
    from slaktbusken.model.dna import DnaMatch, DnaProfile

    data.dna_profiles = [
        DnaProfile(id="d2", person_id="p2", company_id="c", test_type="autosomal"),
        DnaProfile(id="d4", person_id="p4", company_id="c", test_type="autosomal"),
    ]
    data.dna_matches = [DnaMatch(id="m1", profile1_id="d2", profile2_id="d4")]


def _add_source(data: ProjectData) -> None:
    from slaktbusken.model.event import DateValue, Event, Participant, SourceRef
    from slaktbusken.model.source import Source

    data.sources = [Source(id="s1", provider="", source_type="other", title="Kyrkbok")]
    data.events = [
        Event(
            id="e1",
            type="birth",
            participants=[Participant(person_id="p2", role="child")],
            date=DateValue(
                value="1850",
                precision="year",
                source_refs=[SourceRef(source_id="s1", quality="high")],
            ),
        ),
        Event(id="e2", type="birth", participants=[Participant(person_id="p3", role="child")]),
    ]

def _app_fake(ctx: _Panel):
    return SimpleNamespace(
        project_service=ctx.project_service,
        main_window=SimpleNamespace(person_list_panel=ctx.panel),
    )


def _dna_action(ctx: _Panel, person_id: str) -> None:
    from slaktbusken.app import Application

    Application._handle_filter_dna_matches(_app_fake(ctx), person_id)


def test_dna_action_applies_model_and_selects_person(ctx) -> None:
    _add_dna(ctx.data)
    ctx.panel.refresh()
    _dna_action(ctx, "p4")
    model = ctx.panel._applied_filter_model
    assert model.dna_clusters.dna_match_person_id == "p4"
    assert model.total_count() == 1
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE
    assert ctx.panel._toggle_button.text() == TOGGLE_ALL
    assert sorted(ctx.shown_ids()) == ["p2", "p4"]
    assert ctx.panel.get_selected_person_id() == "p4"


def test_dna_action_without_profile_shows_message_and_changes_nothing(ctx) -> None:
    from slaktbusken import app as app_module

    ctx.panel.apply_filter_model(_given_model())
    before = ctx.panel._applied_filter_model
    with patch.object(app_module.QMessageBox, "information") as info:
        _dna_action(ctx, "p1")
    assert info.call_args.args[2] == "Personen har inga DNA-profiler registrerade."
    assert ctx.panel._applied_filter_model is before
    assert sorted(ctx.shown_ids()) == ["p1", "p3"]
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE


def test_actions_replace_previous_conditions(ctx) -> None:
    from slaktbusken.app import Application

    _add_dna(ctx.data)
    _add_source(ctx.data)
    ctx.panel.apply_filter_model(_given_model())
    _dna_action(ctx, "p4")
    model = ctx.panel._applied_filter_model
    assert model.general.given == ""
    assert model.total_count() == 1
    Application._filter_persons_by_source(_app_fake(ctx), "s1")
    model = ctx.panel._applied_filter_model
    assert model.dna_clusters.dna_match_person_id is None
    assert model.events_places.source_id == "s1"
    assert model.total_count() == 1


def test_source_action_applies_source_model(ctx) -> None:
    from slaktbusken.app import Application
    from slaktbusken.services.source_stats import compute_usage_stats

    _add_source(ctx.data)
    ctx.panel.refresh()
    Application._filter_persons_by_source(_app_fake(ctx), "s1")
    assert ctx.panel._applied_filter_model.events_places.source_id == "s1"
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE
    expected = set(compute_usage_stats("s1", ctx.data.events, ctx.data.residences).person_ids)
    assert expected == {"p2"}
    assert set(ctx.shown_ids()) == expected


def test_actions_update_open_dialog(ctx) -> None:
    _add_dna(ctx.data)
    dialog = _open_dialog(ctx)
    _dna_action(ctx, "p4")
    assert dialog.applied_model().dna_clusters.dna_match_person_id == "p4"
    assert dialog.applied_model() is not ctx.panel._applied_filter_model
    dialog.reject()


def test_show_all_then_show_filtered_keeps_action_model(ctx) -> None:
    _add_dna(ctx.data)
    _dna_action(ctx, "p4")
    ctx.panel._toggle_button.setChecked(False)
    assert len(ctx.shown_ids()) == 4
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE
    ctx.panel._toggle_button.setChecked(True)
    assert sorted(ctx.shown_ids()) == ["p2", "p4"]
    assert ctx.panel._applied_filter_model.dna_clusters.dna_match_person_id == "p4"

# ---------------------------------------------------------------------------
# End to end through the real dialog (Requirement 6)
# ---------------------------------------------------------------------------


def test_dialog_receives_project_data_when_opened(ctx) -> None:
    dialog = _open_dialog(ctx)
    assert dialog.isVisible()
    place_selector = dialog._tabs["events_places"]._place_filter
    assert place_selector.findData("pl1") >= 0
    assert place_selector.findData("pl2") >= 0
    persons = dialog._tabs["relationships"]._ancestor.selector._all_persons
    assert {p.id for p in persons} == {"p1", "p2", "p3", "p4"}


def test_dialog_gets_data_added_after_first_open(ctx) -> None:
    dialog = _open_dialog(ctx)
    dialog.reject()
    ctx.data.places.append(Place(id="pl3", type="parish", name="Chalmers"))
    _open_dialog(ctx)
    assert dialog._tabs["events_places"]._place_filter.findData("pl3") >= 0


def test_end_to_end_ok_apply_reopen_cancel_and_close(ctx) -> None:
    panel = ctx.panel
    dialog = _open_dialog(ctx)

    # Edit then OK: list filtered, view switched, dialog closed.
    _type_given(dialog, "ann")
    assert sorted(ctx.shown_ids()) == ["p1", "p2", "p3", "p4"]  # not applied yet
    dialog._ok_button.click()
    assert not dialog.isVisible()
    assert sorted(ctx.shown_ids()) == ["p1", "p3"]
    assert panel._showing_filtered
    assert panel._filter_button.text() == BUTTON_ACTIVE
    assert ctx.counts[-1] == (4, 2)

    # Reopen: dialog shows the applied state.
    dialog = _open_dialog(ctx)
    assert dialog._tabs[TAB_GENERAL]._edits["given"].text() == "ann"
    assert dialog._tab_widget.tabText(0).endswith("(1)")

    # Edit again, Cancel: applied filter kept.
    _type_given(dialog, "bo")
    dialog._cancel_button.click()
    assert not dialog.isVisible()
    assert panel._applied_filter_model.general.given == "ann"
    assert sorted(ctx.shown_ids()) == ["p1", "p3"]
    dialog = _open_dialog(ctx)
    assert dialog._tabs[TAB_GENERAL]._edits["given"].text() == "ann"

    # Apply keeps the dialog open; a later Cancel keeps the Apply result.
    _type_given(dialog, "bo")
    dialog._apply_button.click()
    assert dialog.isVisible()
    assert ctx.shown_ids() == ["p2"]
    _type_given(dialog, "carl")
    dialog._cancel_button.click()
    assert ctx.shown_ids() == ["p2"]
    assert panel._applied_filter_model.general.given == "bo"


def test_dialog_apply_does_not_alias_panel_model(ctx) -> None:
    dialog = _open_dialog(ctx)
    _type_given(dialog, "ann")
    dialog._apply_button.click()
    applied = ctx.panel._applied_filter_model
    _type_given(dialog, "zzz")
    assert applied.general.given == "ann"
    dialog._cancel_button.click()


def test_dialog_apply_in_all_view_switches_view(ctx) -> None:
    dialog = _open_dialog(ctx)
    _type_given(dialog, "carl")
    dialog._ok_button.click()
    assert ctx.panel._showing_filtered
    assert ctx.shown_ids() == ["p4"]


def test_reset_filter_model_resets_button_and_dialog(ctx, spy) -> None:
    dialog = _open_dialog(ctx)
    _type_given(dialog, "ann")
    dialog._ok_button.click()
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE
    spy.reset_mock()

    ctx.panel.reset_filter_model()
    assert ctx.panel._filter_button.text() == BUTTON_PLAIN
    assert ctx.panel._applied_filter_model.total_count() == 0
    assert dialog.applied_model().total_count() == 0
    assert dialog._tabs[TAB_GENERAL]._edits["given"].text() == ""
    assert spy.call_count == 0

    dialog = _open_dialog(ctx)
    assert dialog._tabs[TAB_GENERAL]._edits["given"].text() == ""
    dialog.reject()


def test_evaluations_through_dialog_ok_is_one(ctx, spy) -> None:
    dialog = _open_dialog(ctx)
    _type_given(dialog, "ann")
    assert spy.call_count == 0
    dialog._ok_button.click()
    assert spy.call_count == 1


# ---------------------------------------------------------------------------
# Task 16.1: reset on project open, create, load and close (20.13, 20.14)
# ---------------------------------------------------------------------------


def _fake_application(ctx: _Panel):
    """A stand-in ``Application`` running the real open/close methods on the real panel."""
    from pathlib import Path
    from unittest.mock import MagicMock

    from slaktbusken import app as app_module

    ps = ctx.project_service
    ps.project_path = Path("project.json.gz")
    ps.is_dirty = False
    ps.open_project = MagicMock()
    ps.create_project = MagicMock()

    def _close() -> None:
        ps.project_path = None
        ps.data = ProjectData()

    ps.close_project = MagicMock(side_effect=_close)

    fake = SimpleNamespace(
        main_window=MagicMock(),
        project_service=ps,
        app_settings_service=MagicMock(),
    )
    fake.main_window.person_list_panel = ctx.panel
    fake._confirm_discard_changes = lambda: True
    fake._refresh_recent_projects_menu = lambda: None
    fake._show_recovery_message = lambda: None
    fake._update_status = lambda: None
    fake._close_research_overview = lambda: None
    fake._close_candidate_register = lambda: None
    # The real _update_diagram_panel refreshes the person list from project data.
    fake._update_diagram_panel = ctx.panel.refresh
    fake._reset_person_list_filter = lambda: app_module.Application._reset_person_list_filter(fake)
    return app_module, fake


def _apply_filter_in_filtered_view(ctx: _Panel) -> None:
    ctx.panel.apply_filter_model(_given_model())
    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE
    assert sorted(ctx.shown_ids()) == ["p1", "p3"]


def _assert_filter_reset(ctx: _Panel, total: int) -> None:
    panel = ctx.panel
    assert panel._applied_filter_model.total_count() == 0
    assert panel._filter_button.text() == BUTTON_PLAIN
    assert panel._showing_filtered is False
    assert len(ctx.shown_ids()) == total
    assert ctx.label_text() == f"Antal personer: {total}"


def _open_via(app_module, fake, how: str) -> None:
    from unittest.mock import MagicMock

    if how == "open":
        with patch.object(
            app_module.QFileDialog, "getOpenFileName", return_value=("other.json.gz", "")
        ):
            app_module.Application.open_project(fake)
    elif how == "recent":
        app_module.Application.open_recent_project(fake, "other.json.gz")
    elif how == "startup":
        fake.app_settings_service.get_startup_mode.return_value = "default_project"
        fake.app_settings_service.get_default_project.return_value = __file__
        fake._report_open_failure = lambda e: False
        app_module.Application._auto_open_default_project(fake)
    elif how == "new":
        dialog_cls = MagicMock()
        dialog_cls.DialogCode.Accepted = 1
        dialog_cls.return_value.exec.return_value = 1
        with patch("slaktbusken.ui.dialogs.new_project_dialog.NewProjectDialog", dialog_cls):
            app_module.Application.new_project(fake)
    else:  # pragma: no cover
        raise AssertionError(how)


@pytest.mark.parametrize("how", ["open", "recent", "startup", "new"])
def test_opening_or_creating_a_project_resets_applied_filter(ctx, how) -> None:
    _apply_filter_in_filtered_view(ctx)
    dialog = _open_dialog(ctx)
    _type_given(dialog, "carl")
    app_module, fake = _fake_application(ctx)
    ctx.counts.clear()

    _open_via(app_module, fake, how)

    _assert_filter_reset(ctx, total=4)
    assert dialog.applied_model().total_count() == 0
    assert dialog._tabs[TAB_GENERAL]._edits["given"].text() == ""
    dialog.reject()


def test_opening_a_project_resets_dna_action_filter(ctx) -> None:
    _add_dna(ctx.data)
    _dna_action(ctx, "p4")
    assert sorted(ctx.shown_ids()) == ["p2", "p4"]
    app_module, fake = _fake_application(ctx)

    _open_via(app_module, fake, "recent")

    _assert_filter_reset(ctx, total=4)


def test_closing_a_project_resets_applied_filter(ctx) -> None:
    _apply_filter_in_filtered_view(ctx)
    app_module, fake = _fake_application(ctx)
    # The real _update_diagram_panel clears the list when no project is open.
    fake._update_diagram_panel = lambda: (
        setattr(ctx.panel, "_display_list", []),
        ctx.panel._apply_current_view(),
    )

    app_module.Application.close_project(fake)

    _assert_filter_reset(ctx, total=0)


def test_ordinary_refresh_after_edit_keeps_applied_filter(ctx) -> None:
    _apply_filter_in_filtered_view(ctx)
    ctx.data.persons.append(_person("p5", "Annika"))

    ctx.panel.refresh()

    assert ctx.panel._filter_button.text() == BUTTON_ACTIVE
    assert ctx.panel._applied_filter_model.total_count() == 1
    assert sorted(ctx.shown_ids()) == ["p1", "p3", "p5"]


# ---------------------------------------------------------------------------
# Siblings "Har biologiska" through the dialog (task 17.1)
# ---------------------------------------------------------------------------


def test_dialog_siblings_has_biological_filters_person_list(ctx) -> None:
    from slaktbusken.model.family import Family, ParentChildLink

    ctx.data.families = [
        Family(
            id="f1",
            partners=[],
            children=["p1", "p2", "p3"],
            parent_child_links=[
                ParentChildLink("p1", "p4", "biological"),
                ParentChildLink("p2", "p4", "biological"),
                ParentChildLink("p3", "p4", "adoptive"),
            ],
        )
    ]
    ctx.panel.refresh()

    dialog = _open_dialog(ctx)
    combo = dialog._tabs["relationships"]._combos["siblings"]
    combo.setCurrentIndex(combo.findData("has_biological"))
    entries = [b.text() for b in dialog._sidebar.findChildren(SidebarEntryLabel, "sidebarEntry")]
    assert any("Har biologiska" in e and "Syskon" in e for e in entries)
    dialog._ok_button.click()

    assert sorted(ctx.shown_ids()) == ["p1", "p2"]
