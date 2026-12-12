"""Tests for the lineage-color controls on the settings dialog's Diagram tab."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from slaktbusken.persistence.settings_io import (
    DiagramSettings,
    PersonBoxConfig,
    PersonListConfig,
)
from slaktbusken.ui.dialogs.settings_dialog import SettingsDialog
from slaktbusken.ui.lineage_palette import all_line_ids, color_for


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _dialog(settings: DiagramSettings) -> SettingsDialog:
    return SettingsDialog(
        person_box_config=PersonBoxConfig(),
        diagram_settings=settings,
        person_list_config=PersonListConfig(),
    )


def test_checkbox_is_off_by_default() -> None:
    dialog = _dialog(DiagramSettings())
    assert dialog._check_lineage_colors.isChecked() is False
    assert dialog.diagram_settings.lineage_colors is False


def test_checkbox_reflects_and_returns_the_setting() -> None:
    dialog = _dialog(DiagramSettings(lineage_colors=True))
    assert dialog._check_lineage_colors.isChecked() is True
    assert dialog.diagram_settings.lineage_colors is True
    dialog._check_lineage_colors.setChecked(False)
    assert dialog.diagram_settings.lineage_colors is False


def test_checkbox_is_on_the_diagram_tab() -> None:
    dialog = _dialog(DiagramSettings())
    diagram_tab = dialog._tabs.widget(dialog._tabs.count() - 1)
    assert dialog._tabs.tabText(dialog._tabs.count() - 1) == "Diagram"
    assert diagram_tab.isAncestorOf(dialog._check_lineage_colors)


def test_other_diagram_fields_are_kept() -> None:
    dialog = _dialog(
        DiagramSettings(ancestry_depth=7, background_color="#123456", lineage_colors=True)
    )
    result = dialog.diagram_settings
    assert result.ancestry_depth == 7
    assert result.background_color == "#123456"
    assert result.lineage_colors is True


def test_preview_has_one_swatch_per_line_with_the_palette_color() -> None:
    dialog = _dialog(DiagramSettings())
    assert set(dialog._lineage_swatches) == set(all_line_ids())
    assert len(dialog._lineage_swatches) == 14
    for line_id, swatch in dialog._lineage_swatches.items():
        assert color_for(line_id, False) in swatch.styleSheet()


def test_preview_uses_dark_palette_for_dark_background() -> None:
    dialog = _dialog(DiagramSettings(background_color="#202020"))
    for line_id, swatch in dialog._lineage_swatches.items():
        assert color_for(line_id, True) in swatch.styleSheet()


def test_preview_layout_father_left_mother_right() -> None:
    dialog = _dialog(DiagramSettings())
    dialog._tabs.setCurrentIndex(dialog._tabs.count() - 1)
    dialog.show()
    QApplication.processEvents()

    def pos(line_id):
        return dialog._lineage_swatches[line_id].mapTo(dialog, QPoint(0, 0))

    assert pos(("F",)).x() < pos(("M",)).x()
    assert pos(("F", "F")).x() < pos(("F", "M")).x() < pos(("M", "F")).x()
    assert pos(("F", "F", "F")).x() < pos(("F", "F", "M")).x()
    # Parents on top, great-grandparents at the bottom.
    assert pos(("F",)).y() < pos(("F", "F")).y() < pos(("F", "F", "F")).y()
    dialog.close()
