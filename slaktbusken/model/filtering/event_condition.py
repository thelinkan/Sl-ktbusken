"""Qt-free Event_Condition of the Events and Places filter tab.

This module must not import ``filter_model``; ``filter_model`` imports it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from slaktbusken.ui.swedish_locale import (
    CONDITION_TYPE_LABELS,
    EVENT_TYPE_LABELS,
    FILTER_ALL_EVENT_TYPES,
    FILTER_CAUSE_OF_DEATH_OPTION_LABELS,
    FILTER_DATE_FROM,
    FILTER_DATE_TO,
    FILTER_PLACE_OPTION_LABELS,
    FILTER_SOURCE_OPTION_LABELS,
)

CONDITION_HAS = "has"
CONDITION_MISSING = "missing"
CONDITION_MULTIPLE = "multiple"
EVENT_TYPE_ALL = "all"
EVENT_TYPE_DEATH = "death"

MAXIMUM_EVENT_CONDITIONS = 20


@dataclass
class EventCondition:
    """One dynamic event condition (Requirement 10)."""

    condition_type: str = CONDITION_HAS
    event_type: str = EVENT_TYPE_ALL
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    place_option: str = "empty"
    place_id: Optional[str] = None
    source_option: str = "all"
    cause_of_death_option: str = "all"
    cause_of_death_text: str = ""

    def details_visible(self) -> bool:
        """Date, place and source apply only for Condition_Type Has."""
        return self.condition_type == CONDITION_HAS

    def cause_of_death_visible(self) -> bool:
        """Cause of death applies only for Has and the event type Death."""
        return self.condition_type == CONDITION_HAS and self.event_type == EVENT_TYPE_DEATH

    def description(self) -> str:
        """Swedish description of every applicable part (not truncated)."""
        type_label = CONDITION_TYPE_LABELS.get(self.condition_type, self.condition_type)
        if self.event_type == EVENT_TYPE_ALL:
            event_label = FILTER_ALL_EVENT_TYPES
        else:
            event_label = EVENT_TYPE_LABELS.get(self.event_type, self.event_type)
        parts = [f"{type_label} {event_label}"]
        if self.details_visible():
            if self.date_from:
                parts.append(f"{FILTER_DATE_FROM} {self.date_from}")
            if self.date_to:
                parts.append(f"{FILTER_DATE_TO} {self.date_to}")
            if self.place_option != "empty":
                place = FILTER_PLACE_OPTION_LABELS.get(self.place_option, self.place_option)
                if self.place_option == "specific" and self.place_id is not None:
                    place = f"{place} {self.place_id}"
                parts.append(place)
            if self.source_option != "all":
                parts.append(
                    FILTER_SOURCE_OPTION_LABELS.get(self.source_option, self.source_option)
                )
        if self.cause_of_death_visible() and self.cause_of_death_option != "all":
            cause = FILTER_CAUSE_OF_DEATH_OPTION_LABELS.get(
                self.cause_of_death_option, self.cause_of_death_option
            )
            text = self.cause_of_death_text.strip()
            if self.cause_of_death_option == "specific" and text:
                cause = f"{cause} {text}"
            parts.append(cause)
        return ", ".join(parts)
