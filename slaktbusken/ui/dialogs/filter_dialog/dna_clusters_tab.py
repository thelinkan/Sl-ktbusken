"""DNA and Clusters tab of the filter dialog (Requirements 18, 21.4, 23.5).

A pure view over ``DnaClusterSettings``: it reads and writes the settings
object and emits ``changed``; all filter logic lives in the model/evaluator.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Optional

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtWidgets import QComboBox, QCompleter, QFormLayout, QLineEdit, QWidget

from slaktbusken.model.filtering.filter_model import DnaClusterSettings
from slaktbusken.model.event import Event
from slaktbusken.model.person import Person
from slaktbusken.ui.dialogs.filter_dialog.widgets.person_selector import (
    FilterPersonSelector,
)
from slaktbusken.ui.swedish_locale import (
    FILTER_CLUSTER_PLACEHOLDER,
    FILTER_DNA_PROFILE_LABELS,
    FILTER_FIELD_CLUSTER,
    FILTER_FIELD_DNA_MATCH,
    FILTER_FIELD_DNA_PROFILE,
)

CLUSTER_MAX_LENGTH = 100


class DnaClustersTab(QWidget):
    """Edits a ``DnaClusterSettings`` instance."""

    # Emitted after every user edit.
    changed = Signal()

    def __init__(
        self, settings: DnaClusterSettings, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self._settings = settings

        layout = QFormLayout(self)

        self._profile = QComboBox()
        for key, label in FILTER_DNA_PROFILE_LABELS.items():
            self._profile.addItem(label, key)
        self._profile.currentIndexChanged.connect(self._on_profile_changed)
        layout.addRow(FILTER_FIELD_DNA_PROFILE, self._profile)

        # Offers only persons with a DnaProfile; candidates set by set_persons.
        self._match = FilterPersonSelector(candidate_ids=())
        self._match.person_changed.connect(self._on_match_changed)
        layout.addRow(FILTER_FIELD_DNA_MATCH, self._match)

        # Same completer behaviour as the legacy FilterDialog cluster field.
        self._cluster = QLineEdit()
        self._cluster.setMaxLength(CLUSTER_MAX_LENGTH)
        self._cluster.setPlaceholderText(FILTER_CLUSTER_PLACEHOLDER)
        self._cluster_completer = QCompleter([], self)
        self._cluster_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._cluster_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._cluster.setCompleter(self._cluster_completer)
        self._cluster.textEdited.connect(self._on_cluster_edited)
        layout.addRow(FILTER_FIELD_CLUSTER, self._cluster)

        self.load_from(settings)

    # ------------------------------------------------------------------
    # Project data
    # ------------------------------------------------------------------

    def set_persons(
        self,
        persons: Iterable[Person],
        persons_with_profile_ids: Collection[str],
        events: Optional[list[Event]] = None,
    ) -> None:
        """Refresh the selectable persons (only those with a DnaProfile)."""
        self._match.set_persons(persons, persons_with_profile_ids, events=events)
        self._match.set_person_id(self._settings.dna_match_person_id)

    def set_cluster_names(self, names: list[str]) -> None:
        """Update the cluster-name autocomplete suggestions."""
        model = QStringListModel(list(names), self._cluster_completer)
        self._cluster_completer.setModel(model)

    # ------------------------------------------------------------------
    # Edits
    # ------------------------------------------------------------------

    def _on_profile_changed(self, _index: int) -> None:
        self._settings.profile_existence = self._profile.currentData()
        self.changed.emit()

    def _on_match_changed(self, person_id: Optional[str]) -> None:
        self._settings.dna_match_person_id = person_id
        self.changed.emit()

    def _on_cluster_edited(self, text: str) -> None:
        self._settings.cluster_name = text
        self.changed.emit()

    # ------------------------------------------------------------------
    # Model sync
    # ------------------------------------------------------------------

    def load_from(self, settings: DnaClusterSettings) -> None:
        """Show ``settings`` in the controls without emitting ``changed``."""
        self._settings = settings
        self._profile.blockSignals(True)
        index = self._profile.findData(settings.profile_existence)
        self._profile.setCurrentIndex(index if index >= 0 else 0)
        self._profile.blockSignals(False)
        self._match.set_person_id(settings.dna_match_person_id)
        self._cluster.blockSignals(True)
        self._cluster.setText(settings.cluster_name)
        self._cluster.blockSignals(False)

    def focus_field(self, hint: str) -> None:
        """Focus the control named by a key such as ``dna_clusters.match``."""
        attr = hint.split(".", 1)[-1]
        if attr in ("profile", "profile_existence"):
            self._profile.setFocus()
        elif attr in ("match", "dna_match", "dna_match_person_id"):
            self._match.setFocus()
        elif attr in ("cluster", "cluster_name"):
            self._cluster.setFocus()
