"""Tests for the magnifying glass (Förstoringsglas)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import QApplication, QGroupBox

from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.persistence.app_settings_io import (
    DEFAULT_MAGNIFIER_SIZE,
    DEFAULT_MAGNIFIER_ZOOM,
    MAGNIFIER_SIZE_FACTORS,
    MAGNIFIER_ZOOM_LEVELS,
    AppSettings,
    AppSettingsService,
)
from slaktbusken.persistence.settings_io import (
    DiagramSettings,
    PersonBoxConfig,
    PersonListConfig,
)
from slaktbusken.ui.dialogs.settings_dialog import SettingsDialog
from slaktbusken.ui.diagram_panel import DiagramPanel
from slaktbusken.ui.main_window import ViewType
from slaktbusken.ui.widgets.magnifier_lens import NORMAL_DIAMETER, lens_diameter


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


# ---------------------------------------------------------------------------
# Constants from the specification
# ---------------------------------------------------------------------------


class TestSpecification:
    def test_zoom_levels(self) -> None:
        assert MAGNIFIER_ZOOM_LEVELS == (
            300, 275, 250, 225, 200, 175, 150, 130, 120, 110, 100, 90, 80, 70,
        )

    def test_defaults_are_normal_and_100_percent(self) -> None:
        assert DEFAULT_MAGNIFIER_ZOOM == 100
        assert DEFAULT_MAGNIFIER_SIZE == "normal"
        assert AppSettings().magnifier_zoom == 100
        assert AppSettings().magnifier_size == "normal"

    def test_size_factors(self) -> None:
        assert MAGNIFIER_SIZE_FACTORS == {"large": 1.5, "normal": 1.0, "small": 0.7}

    def test_large_is_fifty_percent_larger_and_small_thirty_percent_smaller(self) -> None:
        assert lens_diameter("normal") == NORMAL_DIAMETER
        assert lens_diameter("large") == round(NORMAL_DIAMETER * 1.5)
        assert lens_diameter("small") == round(NORMAL_DIAMETER * 0.7)

    def test_normal_diameter_fits_three_persons_next_to_oldest_generation(self) -> None:
        # Three persons in the next-to-oldest generation of the ancestry view
        # are two slot pitches (each two box+gap slots) plus one box tall.
        box, gap = 90, 20
        assert NORMAL_DIAMETER >= 2 * (2 * (box + gap)) + box

    def test_unknown_size_falls_back_to_normal(self) -> None:
        assert lens_diameter("huge") == NORMAL_DIAMETER


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


@pytest.fixture
def service(tmp_path) -> AppSettingsService:
    svc = AppSettingsService()
    svc.SETTINGS_PATH = tmp_path / "app_settings.json"
    return svc


class TestPersistence:
    def test_round_trip(self, service: AppSettingsService) -> None:
        service.save(AppSettings(magnifier_zoom=250, magnifier_size="large"))
        other = AppSettingsService()
        other.SETTINGS_PATH = service.SETTINGS_PATH
        loaded = other.load()
        assert loaded.magnifier_zoom == 250
        assert loaded.magnifier_size == "large"

    def test_missing_keys_use_defaults(self, service: AppSettingsService) -> None:
        service.SETTINGS_PATH.write_text("{}", encoding="utf-8")
        loaded = service.load()
        assert loaded.magnifier_zoom == 100
        assert loaded.magnifier_size == "normal"

    @pytest.mark.parametrize(
        "zoom, size",
        [(42, "huge"), ("200", 3), (True, None), ([1], ["x"]), (None, {})],
    )
    def test_invalid_values_use_defaults(self, service, zoom, size) -> None:
        import json

        service.SETTINGS_PATH.write_text(
            json.dumps({"magnifier_zoom": zoom, "magnifier_size": size}),
            encoding="utf-8",
        )
        loaded = service.load()
        assert loaded.magnifier_zoom == 100
        assert loaded.magnifier_size == "normal"


# ---------------------------------------------------------------------------
# Settings dialog (Program tab)
# ---------------------------------------------------------------------------


def _dialog(service: AppSettingsService | None = None) -> SettingsDialog:
    return SettingsDialog(
        person_box_config=PersonBoxConfig(),
        diagram_settings=DiagramSettings(),
        person_list_config=PersonListConfig(),
        app_settings_service=service,
    )


class TestSettingsDialog:
    def test_section_is_on_the_program_tab(self) -> None:
        dialog = _dialog()
        assert dialog._tabs.tabText(0) == "Program"
        program_tab = dialog._tabs.widget(0)
        assert program_tab.isAncestorOf(dialog._magnifier_zoom_combo)
        assert program_tab.isAncestorOf(dialog._magnifier_size_combo)
        assert "Förstoringsglas" in [
            g.title() for g in program_tab.findChildren(QGroupBox)
        ]

    def test_zoom_combo_offers_exactly_the_specified_levels(self) -> None:
        dialog = _dialog()
        combo = dialog._magnifier_zoom_combo
        assert [combo.itemData(i) for i in range(combo.count())] == list(
            MAGNIFIER_ZOOM_LEVELS
        )
        assert [combo.itemText(i) for i in range(combo.count())][0] == "300%"
        assert combo.itemText(combo.count() - 1) == "70%"

    def test_size_combo_offers_stor_normal_liten(self) -> None:
        dialog = _dialog()
        combo = dialog._magnifier_size_combo
        assert [combo.itemText(i) for i in range(combo.count())] == [
            "Stor", "Normal", "Liten",
        ]
        assert [combo.itemData(i) for i in range(combo.count())] == [
            "large", "normal", "small",
        ]

    def test_defaults_are_100_percent_and_normal(self) -> None:
        dialog = _dialog()
        assert dialog.magnifier_zoom == 100
        assert dialog.magnifier_size == "normal"

    def test_dialog_shows_the_saved_values_and_returns_edits(self, service) -> None:
        service._settings = AppSettings(magnifier_zoom=175, magnifier_size="small")
        dialog = _dialog(service)
        assert dialog.magnifier_zoom == 175
        assert dialog.magnifier_size == "small"
        dialog._magnifier_zoom_combo.setCurrentIndex(
            dialog._magnifier_zoom_combo.findData(70)
        )
        dialog._magnifier_size_combo.setCurrentIndex(
            dialog._magnifier_size_combo.findData("large")
        )
        assert dialog.magnifier_zoom == 70
        assert dialog.magnifier_size == "large"


# ---------------------------------------------------------------------------
# Toolbar
# ---------------------------------------------------------------------------


class TestToolbar:
    def test_checkable_text_button_in_toolbar(self) -> None:
        from slaktbusken.ui.main_window import MainWindow

        window = MainWindow(MagicMock())
        try:
            action = window.action_magnifier
            assert action.text() == "Förstoringsglas"
            assert action.isCheckable()
            assert not action.isChecked()
            assert action in window.toolbar.actions()
        finally:
            window.close()

    def test_toggle_switches_the_lens(self) -> None:
        from slaktbusken.ui.main_window import MainWindow

        window = MainWindow(MagicMock())
        try:
            window._update_project_actions(True)
            assert window.action_magnifier.isEnabled()
            window.action_magnifier.setChecked(True)
            assert window.diagram_panel.magnifier.is_active
            window.action_magnifier.setChecked(False)
            assert not window.diagram_panel.magnifier.is_active
        finally:
            window.close()

    def test_disabled_and_switched_off_without_project(self) -> None:
        from slaktbusken.ui.main_window import MainWindow

        window = MainWindow(MagicMock())
        try:
            window._update_project_actions(True)
            window.action_magnifier.setChecked(True)
            window._update_project_actions(False)
            assert not window.action_magnifier.isEnabled()
            assert not window.action_magnifier.isChecked()
            assert not window.diagram_panel.magnifier.is_active
        finally:
            window.close()


# ---------------------------------------------------------------------------
# The lens itself, in all three views
# ---------------------------------------------------------------------------


def _person(pid: str, sex: str) -> Person:
    return Person(id=pid, sex=sex, names=[Name(type="birth", given=pid, surname="X")])


def _family(fid: str, father: str, mother: str, children: list[str]) -> Family:
    return Family(
        id=fid,
        partners=[
            FamilyPartner(person_id=father, role="father"),
            FamilyPartner(person_id=mother, role="mother"),
        ],
        children=children,
        parent_child_links=[
            ParentChildLink(child_id=c, parent_id=p, parentage_type="biological")
            for c in children
            for p in (father, mother)
        ],
    )


def _panel(view: ViewType) -> DiagramPanel:
    data = ProjectData(
        project=ProjectMetadata(title="T", main_person_id="me"),
        persons=[_person("me", "M"), _person("dad", "M"), _person("mom", "F"),
                 _person("kid", "M"), _person("wife", "F")],
        families=[
            _family("f1", "dad", "mom", ["me"]),
            _family("f2", "me", "wife", ["kid"]),
        ],
    )
    panel = DiagramPanel()
    panel.resize(900, 700)
    panel._project_data = data
    panel._person_box_config = PersonBoxConfig()
    panel._diagram_settings = DiagramSettings()
    panel._active_person_id = "me"
    panel._current_view = view
    panel._refresh_diagram()
    panel.show()
    QApplication.processEvents()
    return panel


def _move_mouse(panel: DiagramPanel, pos: QPoint) -> None:
    viewport = panel._view.viewport()
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(pos),
        QPointF(viewport.mapToGlobal(pos)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(viewport, event)


@pytest.mark.parametrize("view", [ViewType.FAMILY, ViewType.ANCESTRY, ViewType.DESCENDANTS])
class TestLensInAllViews:
    def test_lens_is_off_by_default_and_hidden(self, view) -> None:
        panel = _panel(view)
        assert not panel.magnifier.is_active
        assert not panel.magnifier.isVisible()
        panel.close()

    def test_lens_follows_the_mouse_when_active(self, view) -> None:
        panel = _panel(view)
        panel.set_magnifier_enabled(True)
        _move_mouse(panel, QPoint(300, 250))
        lens = panel.magnifier
        assert lens.isVisible()
        assert lens.geometry().center().x() in range(299, 302)
        assert lens.geometry().center().y() in range(249, 252)
        _move_mouse(panel, QPoint(400, 300))
        assert lens.geometry().center().x() in range(399, 402)
        panel.set_magnifier_enabled(False)
        assert not lens.isVisible()
        panel.close()

    def test_lens_does_not_take_mouse_events(self, view) -> None:
        panel = _panel(view)
        assert panel.magnifier.testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        panel.close()

    def test_lens_shows_the_scene_magnified(self, view) -> None:
        panel = _panel(view)
        scene = panel._scene
        box = next(
            item for item in scene.items()
            if getattr(item, "person_id", None) == "me"
        )
        rect = box.sceneBoundingRect()
        # Put the lens on the middle of the main person's top edge. That
        # border is orange and 2.5 px thick, so its thickness shows the zoom.
        # (Offset sideways: views draw a connector line into the top center.)
        viewport_pos = panel._view.mapFromScene(rect.center().x() + 60, rect.top() + 1.0)
        panel._scene.setBackgroundBrush(QColor("#f0f0f0"))
        panel.set_magnifier_enabled(True)

        def border_thickness(zoom: int) -> int:
            panel.set_magnifier_settings(zoom, "normal")
            _move_mouse(panel, viewport_pos)
            image = panel.magnifier.grab().toImage()
            center = image.width() // 2
            return sum(
                1
                for y in range(center - 15, center + 16)
                if image.pixelColor(center, y).saturation() > 100
            )

        thin = border_thickness(100)
        thick = border_thickness(300)
        assert thick >= 5 and thick >= 2 * thin, (thin, thick)

        # The ring is drawn around the circle.
        image = panel.magnifier.grab().toImage()
        assert image.pixelColor(image.width() // 2, 3).lightness() < 100
        panel.close()


class TestLensSettings:
    def test_zoom_and_size_are_applied(self) -> None:
        panel = _panel(ViewType.ANCESTRY)
        lens = panel.magnifier
        panel.set_magnifier_settings(250, "large")
        assert lens.zoom_percent == 250
        assert lens.size_key == "large"
        assert lens.diameter == lens_diameter("large")
        panel.set_magnifier_settings(70, "small")
        assert lens.zoom_percent == 70
        assert lens.diameter == lens_diameter("small")
        panel.close()

    def test_invalid_settings_fall_back_to_defaults(self) -> None:
        panel = _panel(ViewType.FAMILY)
        panel.set_magnifier_settings(999, "gigantic")
        assert panel.magnifier.zoom_percent == 100
        assert panel.magnifier.size_key == "normal"
        panel.close()

    def test_lens_is_never_larger_than_the_viewport(self) -> None:
        panel = _panel(ViewType.ANCESTRY)
        panel.set_magnifier_settings(100, "large")
        viewport = panel._view.viewport()
        panel.set_magnifier_enabled(True)
        _move_mouse(panel, QPoint(100, 100))
        assert panel.magnifier.width() <= min(viewport.width(), viewport.height())
        panel.close()

    def test_lens_zoom_is_absolute_not_relative_to_the_view(self) -> None:
        panel = _panel(ViewType.FAMILY)
        panel.set_magnifier_settings(200, "normal")
        panel._view.set_zoom(0.5)
        panel.set_magnifier_enabled(True)
        _move_mouse(panel, QPoint(300, 250))
        assert panel.magnifier.zoom_percent == 200
        # Changing the view zoom does not change the lens setting.
        panel._view.set_zoom(2.0)
        assert panel.magnifier.zoom_percent == 200
        panel.close()
