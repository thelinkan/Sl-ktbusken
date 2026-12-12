"""Events and Places tab evaluation of the extended person filter.

Pure logic (no Qt). Evaluates the Place_Filter and the Event_Conditions over
the Person_Events of each candidate. All active parts are combined with AND.
"""

from __future__ import annotations

from functools import lru_cache

from slaktbusken.model.event import Event
from slaktbusken.model.event_citations import event_citations
from slaktbusken.model.filtering.date_range import event_date_matches, parse_date_range
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.event_condition import (
    CONDITION_HAS,
    CONDITION_MISSING,
    CONDITION_MULTIPLE,
    EVENT_TYPE_ALL,
    EventCondition,
)
from slaktbusken.model.filtering.filter_model import EventsPlacesSettings


def _type_matches(condition: EventCondition, event: Event) -> bool:
    return condition.event_type == EVENT_TYPE_ALL or event.type == condition.event_type


def _event_satisfies(ctx: EvaluationContext, condition: EventCondition, event: Event) -> bool:
    """Whether one event satisfies every requirement of a Has condition.

    All requirements must hold for the same single event. Hidden fields
    (per Condition_Type and event type) are ignored.
    """
    if not _type_matches(condition, event):
        return False
    if condition.details_visible():
        if not _date_ok(condition, event):
            return False
        if not _place_ok(ctx, condition, event):
            return False
        if not _source_ok(condition, event):
            return False
    if condition.cause_of_death_visible() and not _cause_ok(condition, event):
        return False
    return True


def _date_ok(condition: EventCondition, event: Event) -> bool:
    # Parsed per event call but cheap; cached on the condition's text pair.
    result = _parse_cached(condition.date_from, condition.date_to)
    if not result.ok or result.range is None:
        return False
    return event_date_matches(event.date, result.range)


@lru_cache(maxsize=256)
def _parse_cached(date_from: str | None, date_to: str | None):
    return parse_date_range(date_from, date_to)


def _place_ok(ctx: EvaluationContext, condition: EventCondition, event: Event) -> bool:
    option = condition.place_option
    if option == "has":
        return event.place is not None
    if option == "missing":
        return event.place is None
    if option == "specific":
        if condition.place_id is None:
            return True
        return (
            event.place is not None
            and event.place.place_id in ctx.place_descendants(condition.place_id)
        )
    return True


def _source_ok(condition: EventCondition, event: Event) -> bool:
    option = condition.source_option
    if option == "has":
        return len(event_citations(event)) > 0
    if option == "missing":
        return len(event_citations(event)) == 0
    return True


def _cause_ok(condition: EventCondition, event: Event) -> bool:
    option = condition.cause_of_death_option
    cause = (event.cause_of_death or "").strip()
    if option == "has":
        return bool(cause)
    if option == "missing":
        return not cause
    if option == "specific":
        needle = condition.cause_of_death_text.strip()
        if not needle:
            return True
        return needle.casefold() in cause.casefold()
    return True


def _condition_holds(
    ctx: EvaluationContext, condition: EventCondition, events: list[Event]
) -> bool:
    """Evaluate one Event_Condition over a person's distinct events."""
    kind = condition.condition_type
    if kind == CONDITION_HAS:
        return any(_event_satisfies(ctx, condition, e) for e in events)
    if kind == CONDITION_MISSING:
        return not any(_type_matches(condition, e) for e in events)
    if kind == CONDITION_MULTIPLE:
        counts: dict[str, set[str]] = {}
        for event in events:
            if _type_matches(condition, event):
                counts.setdefault(event.type, set()).add(event.id)
        return any(len(ids) >= 2 for ids in counts.values())
    return True


def _distinct(events: list[Event]) -> list[Event]:
    seen: set[str] = set()
    result: list[Event] = []
    for event in events:
        if event.id not in seen:
            seen.add(event.id)
            result.append(event)
    return result


def filter_events_places(
    ctx: EvaluationContext, settings: EventsPlacesSettings, candidates: set[str]
) -> set[str]:
    """Return the subset of ``candidates`` that satisfies the Events and Places tab.

    Neutral settings (no place, no conditions) return ``candidates`` unchanged.
    """
    place_id = settings.place_id
    conditions = settings.conditions
    source_id = settings.source_id
    if source_id is not None:
        candidates = candidates & ctx.source_person_ids(source_id)
    if place_id is None and not conditions:
        return set(candidates)

    descendants = ctx.place_descendants(place_id) if place_id is not None else None
    result: set[str] = set()
    for person_id in candidates:
        events = _distinct(ctx.person_events(person_id))
        if descendants is not None and not any(
            e.place is not None and e.place.place_id in descendants for e in events
        ):
            continue
        if all(_condition_holds(ctx, c, events) for c in conditions):
            result.add(person_id)
    return result
