"""GUI tests for ResearchCasesTab (task 8.9; Requirements 19.1, 19.5, 19.6, 19.9, 25.5)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from slaktbusken.model.filtering.filter_model import ResearchSettings
from slaktbusken.ui.dialogs.filter_dialog.research_cases_tab import ResearchCasesTab

# Frozen copy of the option lists of the pre-0.4.0 filter dialog (key, label).
RESEARCH_EXISTENCE_OPTIONS = [
    ("all", "Alla personer"),
    ("has", "Har forskningsärenden"),
    ("none", "Saknar forskningsärenden"),
]
RESEARCH_STATUS_OPTIONS = [
    ("all", "Alla statusar"),
    ("open", "Minst ett ej avslutat ärende"),
    ("closed_only", "Enbart avslutade ärenden"),
]
RESEARCH_ACTION_OPTIONS = [
    ("all", "Alla åtgärder"),
    ("pending", "Minst en ej genomförd åtgärd"),
    ("completed", "Minst en genomförd åtgärd"),
    ("none", "Inga forskningsåtgärder"),
]

TIP = "Gäller inte personer som saknar forskningsärenden."


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def settings() -> ResearchSettings:
    return ResearchSettings()


@pytest.fixture
def tab(qapp, settings):
    widget = ResearchCasesTab(settings)
    widget.show()
    yield widget
    widget.close()


def _items(combo) -> list[tuple[str, str]]:
    return [(combo.itemData(i), combo.itemText(i)) for i in range(combo.count())]


def _select(combo, key: str) -> None:
    combo.setCurrentIndex(combo.findData(key))


class TestOptions:
    def test_options_equal_legacy_lists(self, tab) -> None:
        combos = tab._combos
        assert _items(combos["cases"]) == RESEARCH_EXISTENCE_OPTIONS
        assert _items(combos["status"]) == RESEARCH_STATUS_OPTIONS
        assert _items(combos["actions"]) == RESEARCH_ACTION_OPTIONS
        assert [t for _, t in _items(combos["actions"])] == [
            "Alla åtgärder",
            "Minst en ej genomförd åtgärd",
            "Minst en genomförd åtgärd",
            "Inga forskningsåtgärder",
        ]

    def test_order_and_defaults(self, tab) -> None:
        assert list(tab._combos) == ["cases", "status", "actions"]
        for combo in tab._combos.values():
            assert combo.currentIndex() == 0
            assert combo.isEnabled()
            assert combo.toolTip() == ""

    def test_labels(self, tab) -> None:
        form = tab.layout().itemAt(0).layout()
        labels = [form.itemAt(i, form.ItemRole.LabelRole).widget().text() for i in range(3)]
        assert labels == ["Ärenden:", "Status:", "Åtgärder:"]


class TestDependency:
    def test_none_disables_resets_and_sets_tooltip(self, tab, settings) -> None:
        _select(tab._combos["cases"], "has")
        _select(tab._combos["status"], "open")
        _select(tab._combos["actions"], "pending")
        assert (settings.status, settings.actions) == ("open", "pending")

        _select(tab._combos["cases"], "none")
        for name in ("status", "actions"):
            combo = tab._combos[name]
            assert combo.currentIndex() == 0
            assert not combo.isEnabled()
            assert combo.toolTip() == TIP
        assert (settings.cases, settings.status, settings.actions) == ("none", "all", "all")

    def test_changing_away_reenables_and_clears_tooltip(self, tab) -> None:
        _select(tab._combos["cases"], "none")
        _select(tab._combos["cases"], "has")
        for name in ("status", "actions"):
            assert tab._combos[name].isEnabled()
            assert tab._combos[name].toolTip() == ""
            assert tab._combos[name].currentIndex() == 0

    def test_load_from_none_applies_dependency(self, tab) -> None:
        loaded = ResearchSettings(cases="none", status="open", actions="pending")
        tab.load_from(loaded)
        assert tab._combos["cases"].currentData() == "none"
        for name in ("status", "actions"):
            assert not tab._combos[name].isEnabled()
            assert tab._combos[name].toolTip() == TIP
            assert tab._combos[name].currentIndex() == 0
        assert (loaded.status, loaded.actions) == ("all", "all")

    def test_load_from_regular_values(self, tab) -> None:
        tab.load_from(ResearchSettings(cases="has", status="closed_only", actions="completed"))
        assert tab._combos["status"].currentData() == "closed_only"
        assert tab._combos["actions"].currentData() == "completed"
        assert tab._combos["status"].isEnabled()


class TestModelAndSignals:
    def test_writes_to_model(self, tab, settings) -> None:
        _select(tab._combos["cases"], "has")
        _select(tab._combos["status"], "closed_only")
        _select(tab._combos["actions"], "none")
        assert (settings.cases, settings.status, settings.actions) == (
            "has", "closed_only", "none",
        )

    def test_changed_emitted_per_user_edit(self, tab) -> None:
        count: list[int] = []
        tab.changed.connect(lambda: count.append(1))
        _select(tab._combos["status"], "open")
        assert len(count) == 1
        _select(tab._combos["cases"], "none")
        assert len(count) == 2

    def test_load_from_does_not_emit_or_rebind_wrongly(self, tab) -> None:
        count: list[int] = []
        tab.changed.connect(lambda: count.append(1))
        other = ResearchSettings(cases="has", status="open")
        tab.load_from(other)
        assert count == []
        _select(tab._combos["actions"], "pending")
        assert other.actions == "pending"

    def test_focus_hint(self, tab) -> None:
        tab.setFocus()
        for name in ("status", "actions", "cases"):
            tab.focus_field(f"research.{name}")
            assert tab._combos[name].hasFocus() or QApplication.focusWidget() is tab._combos[name]

    def test_unknown_focus_hint_ignored(self, tab) -> None:
        tab.focus_field("research.unknown")


class TestSidebarReset:
    def _conditions(self, settings) -> dict:
        return {c.key: c for c in settings.active_conditions()}

    def test_reset_cases_none_then_load_from(self, tab, settings) -> None:
        _select(tab._combos["cases"], "none")
        conditions = self._conditions(settings)
        assert "research.cases" in conditions
        conditions["research.cases"].reset()
        tab.load_from(settings)
        assert settings.cases == "all"
        for name in ("status", "actions"):
            assert tab._combos[name].isEnabled()
            assert tab._combos[name].toolTip() == ""

    def test_reset_status_keeps_others(self, tab, settings) -> None:
        _select(tab._combos["cases"], "has")
        _select(tab._combos["status"], "open")
        _select(tab._combos["actions"], "completed")
        self._conditions(settings)["research.status"].reset()
        tab.load_from(settings)
        assert tab._combos["status"].currentData() == "all"
        assert tab._combos["actions"].currentData() == "completed"
        assert tab._combos["cases"].currentData() == "has"
        assert tab._combos["status"].isEnabled()
