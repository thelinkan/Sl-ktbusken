"""Date range handling for the Event_Condition of the filter.

Pure module: no Qt. Filter dates are read as Gregorian ISO text (ÅÅÅÅ,
ÅÅÅÅ-MM or ÅÅÅÅ-MM-DD). A from date expands to the first day and a to date to
the last day of its year or month. Event dates are compared through
``date_semantics.date_bounds`` with both end days counted as inside the span.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Optional

from slaktbusken.model.date_semantics import (
    DateBounds,
    _parse_iso,
    date_bounds,
    is_real_date,
)
from slaktbusken.model.event import DateValue

ERROR_UNREADABLE_FROM = "unreadable_from"
ERROR_UNREADABLE_TO = "unreadable_to"
ERROR_FROM_AFTER_TO = "from_after_to"


@dataclass(frozen=True)
class DateRange:
    """Inclusive filter span; ``None`` means open on that side."""

    start: Optional[date] = None
    end: Optional[date] = None

    @property
    def is_empty(self) -> bool:
        """True when neither bound is set (no date restriction)."""
        return self.start is None and self.end is None


@dataclass(frozen=True)
class DateRangeResult:
    """Parsed range, or the first error found (``error`` is one of the
    ``ERROR_*`` constants)."""

    range: Optional[DateRange] = None
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None


def parse_filter_date(text: Optional[str], *, is_end: bool) -> Optional[date]:
    """Inclusive day bound for *text*; ``None`` for blank text.

    Year and month precision give the first day (from) or last day (to).
    Raises ``ValueError`` when the text cannot be read as a real date.
    """
    if text is None or not text.strip():
        return None
    parsed = _parse_iso(text)
    if parsed is None or not is_real_date(text.strip(), "gregorian"):
        raise ValueError(text)
    year, month, day = parsed
    if year < 1:
        raise ValueError(text)
    if month is None:
        return date(year, 12, 31) if is_end else date(year, 1, 1)
    if day is None:
        day = calendar.monthrange(year, month)[1] if is_end else 1
    return date(year, month, day)


def parse_date_range(from_text: Optional[str], to_text: Optional[str]) -> DateRangeResult:
    """Parse both sides. Unreadable text and from-after-to are distinct
    errors; equal from and to is valid."""
    try:
        start = parse_filter_date(from_text, is_end=False)
    except ValueError:
        return DateRangeResult(error=ERROR_UNREADABLE_FROM)
    try:
        end = parse_filter_date(to_text, is_end=True)
    except ValueError:
        return DateRangeResult(error=ERROR_UNREADABLE_TO)
    if start is not None and end is not None and start > end:
        return DateRangeResult(error=ERROR_FROM_AFTER_TO)
    return DateRangeResult(range=DateRange(start, end))


def bounds_overlap_range(bounds: Optional[DateBounds], date_range: DateRange) -> bool:
    """Whether an event's Date_Bounds overlap the filter span.

    An open side of the bounds is earlier than every from date and later than
    every to date. Without any filter bound every event matches; with a bound,
    missing or unknown bounds never match.
    """
    if date_range.is_empty:
        return True
    if bounds is None or not bounds.known:
        return False
    if date_range.start is not None and bounds.latest is not None:
        if bounds.latest < date_range.start:
            return False
    if date_range.end is not None and bounds.earliest is not None:
        if bounds.earliest > date_range.end:
            return False
    return True


def event_date_matches(dv: Optional[DateValue], date_range: DateRange) -> bool:
    """Whether the event date *dv* (``None`` when missing) matches the span."""
    if date_range.is_empty:
        return True
    if dv is None:
        return False
    return bounds_overlap_range(date_bounds(dv), date_range)
