"""Pure (Qt-free) Edited/Applied state pair of the filter dialog (Requirement 6)."""

from __future__ import annotations

from slaktbusken.model.filtering.filter_model import FilterModel


class FilterStatePair:
    """Holds the Edited_State and the Applied_State without shared references."""

    def __init__(self, applied: FilterModel | None = None) -> None:
        self.applied: FilterModel = applied.clone() if applied is not None else FilterModel()
        self.edited: FilterModel = self.applied.clone()

    def apply(self) -> None:
        """Copy the edited state into the applied state; the dialog stays open."""
        self.applied = self.edited.clone()

    def ok(self) -> None:
        """Same state effect as ``apply``; the caller closes the dialog."""
        self.apply()

    def cancel(self) -> None:
        """Discard edits: the edited state becomes a copy of the applied state."""
        self.edited = self.applied.clone()
