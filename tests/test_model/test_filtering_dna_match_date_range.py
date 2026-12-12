"""Unit tests for slaktbusken/model/filtering/dna_match.py and date_range.py.

Covers extend-filter Requirements 12.2-12.5, 12.7-12.12, 18.6, 18.7, 18.11,
25.2 and 25.4.
"""

from datetime import date

import pytest

from slaktbusken.model.dna import DnaMatch, DnaProfile
from slaktbusken.model.event import DateValue
from slaktbusken.model.filtering.date_range import (
    ERROR_FROM_AFTER_TO,
    ERROR_UNREADABLE_FROM,
    ERROR_UNREADABLE_TO,
    DateRange,
    event_date_matches,
    parse_date_range,
    parse_filter_date,
)
from slaktbusken.model.filtering.dna_match import dna_match_person_ids


# --- dna_match_person_ids ---


def _profile(pid, person):
    return DnaProfile(id=pid, person_id=person, company_id="c1", test_type="autosomal")


def _match(mid, p1, p2):
    return DnaMatch(id=mid, profile1_id=p1, profile2_id=p2)


def test_match_found_when_own_profile_is_profile1():
    profiles = [_profile("pr1", "A"), _profile("pr2", "B")]
    assert dna_match_person_ids("A", profiles, [_match("m1", "pr1", "pr2")]) == {"A", "B"}


def test_match_found_when_own_profile_is_profile2():
    profiles = [_profile("pr1", "A"), _profile("pr2", "B")]
    assert dna_match_person_ids("A", profiles, [_match("m1", "pr2", "pr1")]) == {"A", "B"}


def test_several_profiles_and_matches_are_combined():
    profiles = [
        _profile("pr1", "A"),
        _profile("pr2", "A"),
        _profile("pr3", "B"),
        _profile("pr4", "C"),
        _profile("pr5", "D"),
    ]
    matches = [_match("m1", "pr1", "pr3"), _match("m2", "pr4", "pr2")]
    assert dna_match_person_ids("A", profiles, matches) == {"A", "B", "C"}


def test_zero_matches_returns_only_selected_person():
    profiles = [_profile("pr1", "A"), _profile("pr2", "B")]
    assert dna_match_person_ids("A", profiles, []) == {"A"}
    assert dna_match_person_ids("A", profiles, [_match("m1", "pr2", "pr2")]) == {"A"}


def test_person_without_profiles_returns_only_selected_person():
    profiles = [_profile("pr1", "B"), _profile("pr2", "C")]
    assert dna_match_person_ids("A", profiles, [_match("m1", "pr1", "pr2")]) == {"A"}


# --- parse_filter_date / parse_date_range ---


@pytest.mark.parametrize(
    "text,is_end,expected",
    [
        ("1850", False, date(1850, 1, 1)),
        ("1850", True, date(1850, 12, 31)),
        ("1850-03", False, date(1850, 3, 1)),
        ("1850-03", True, date(1850, 3, 31)),
        ("1850-02", True, date(1850, 2, 28)),
        ("1852-02", True, date(1852, 2, 29)),
        ("1850-03-15", False, date(1850, 3, 15)),
        ("1850-03-15", True, date(1850, 3, 15)),
    ],
)
def test_precision_expansion(text, is_end, expected):
    assert parse_filter_date(text, is_end=is_end) == expected


@pytest.mark.parametrize("text", [None, "", "   "])
def test_blank_date_is_open(text):
    assert parse_filter_date(text, is_end=False) is None


@pytest.mark.parametrize("text", ["abc", "1850-13", "1850-02-30", "1850-1-1", "0000", "50"])
def test_unreadable_date_raises(text):
    with pytest.raises(ValueError):
        parse_filter_date(text, is_end=False)


def test_open_ended_ranges():
    r = parse_date_range("1850", None)
    assert r.ok and r.range == DateRange(date(1850, 1, 1), None)
    r = parse_date_range("", "1860-06")
    assert r.ok and r.range == DateRange(None, date(1860, 6, 30))
    r = parse_date_range(None, None)
    assert r.ok and r.range.is_empty


def test_equal_from_and_to_is_valid():
    r = parse_date_range("1850-05-05", "1850-05-05")
    assert r.ok and r.range == DateRange(date(1850, 5, 5), date(1850, 5, 5))
    assert parse_date_range("1850", "1850").ok


def test_from_after_to_error():
    assert parse_date_range("1860", "1850").error == ERROR_FROM_AFTER_TO
    assert parse_date_range("1850-06-02", "1850-06-01").error == ERROR_FROM_AFTER_TO


def test_unreadable_errors_are_distinct():
    assert parse_date_range("xx", "1850").error == ERROR_UNREADABLE_FROM
    assert parse_date_range("1850", "xx").error == ERROR_UNREADABLE_TO
    assert parse_date_range("xx", "yy").error == ERROR_UNREADABLE_FROM
    assert parse_date_range("xx", "1850").range is None


# --- event_date_matches ---


def _exact(value, precision="day", **kw):
    return DateValue(value=value, precision=precision, **kw)


def _approx(qualifier, value, value_to=None, **kw):
    return DateValue(value=value, precision="approximate", qualifier=qualifier, value_to=value_to, **kw)


def _range(a, b):
    return parse_date_range(a, b).range


def test_empty_range_matches_everything_including_missing_date():
    empty = DateRange()
    assert event_date_matches(None, empty)
    assert event_date_matches(_exact("1850-01-01"), empty)
    assert event_date_matches(_approx("unparsed", "", original_text="x"), empty)


def test_missing_or_unparsed_date_never_matches_a_bound():
    r = _range("1800", None)
    assert not event_date_matches(None, r)
    unparsed = DateValue(value="", precision="approximate", qualifier="unparsed", original_text="omkring jul")
    assert not event_date_matches(unparsed, r)


def test_inclusive_boundaries_exact_day():
    r = _range("1850-03-10", "1850-03-20")
    assert event_date_matches(_exact("1850-03-10"), r)
    assert event_date_matches(_exact("1850-03-20"), r)
    assert not event_date_matches(_exact("1850-03-09"), r)
    assert not event_date_matches(_exact("1850-03-21"), r)


def test_year_and_month_precision_expansion_in_matching():
    r = _range("1850", "1850")
    assert event_date_matches(_exact("1850-01-01"), r)
    assert event_date_matches(_exact("1850-12-31"), r)
    assert not event_date_matches(_exact("1849-12-31"), r)
    assert not event_date_matches(_exact("1851-01-01"), r)
    m = _range("1850-02", "1850-02")
    assert event_date_matches(_exact("1850-02-28"), m)
    assert not event_date_matches(_exact("1850-03-01"), m)


def test_event_with_year_precision_overlaps_range():
    r = _range("1850-06-01", "1850-06-30")
    assert event_date_matches(_exact("1850", "year"), r)
    assert not event_date_matches(_exact("1851", "year"), r)


def test_open_ended_range_matching():
    assert event_date_matches(_exact("1900"), _range("1850", None))
    assert not event_date_matches(_exact("1849"), _range("1850", None))
    assert event_date_matches(_exact("1800"), _range(None, "1850"))
    assert not event_date_matches(_exact("1851"), _range(None, "1850"))


def test_qualifier_before_after_from_to():
    r = _range("1850", "1850")
    assert event_date_matches(_approx("before", "1860"), r)       # open start
    assert not event_date_matches(_approx("before", "1850-01-01"), r)  # latest 1849-12-31
    assert event_date_matches(_approx("after", "1840"), r)
    assert not event_date_matches(_approx("after", "1850-12-31"), r)
    assert event_date_matches(_approx("from", "1840"), r)
    assert not event_date_matches(_approx("from", "1851"), r)
    assert event_date_matches(_approx("to", "1860"), r)
    assert not event_date_matches(_approx("to", "1849"), r)


def test_open_side_event_against_single_sided_filter():
    # An open-start event ("before") is earlier than every from date but
    # still overlaps a from-only filter when its latest day is on/after it.
    assert event_date_matches(_approx("before", "1900"), _range("1850", None))
    assert not event_date_matches(_approx("before", "1800"), _range("1850", None))
    assert event_date_matches(_approx("after", "1800"), _range(None, "1850"))
    assert not event_date_matches(_approx("after", "1900"), _range(None, "1850"))


def test_qualifier_about_estimated_calculated_interpreted():
    r = _range("1850", "1850")
    for q in ("about", "estimated", "calculated"):
        assert event_date_matches(_approx(q, "1850-05"), r)
        assert not event_date_matches(_approx(q, "1851-05"), r)
    interp = _approx("interpreted", "1850-05", original_text="midsommar 1850")
    assert event_date_matches(interp, r)


def test_legacy_exact_with_approximate_precision():
    dv = DateValue(value="1850", precision="approximate")
    assert event_date_matches(dv, _range("1850-06", "1850-06"))
    assert not event_date_matches(dv, _range("1851", None))


def test_between_and_from_to_ranges_overlap():
    r = _range("1850-06-01", "1850-06-30")
    for q in ("between", "from_to"):
        assert event_date_matches(_approx(q, "1850-01-01", "1850-06-01"), r)
        assert event_date_matches(_approx(q, "1850-06-30", "1855"), r)
        assert event_date_matches(_approx(q, "1840", "1860"), r)  # spans filter
        assert not event_date_matches(_approx(q, "1850-01-01", "1850-05-31"), r)
        assert not event_date_matches(_approx(q, "1850-07-01", "1855"), r)


def test_range_qualifier_without_end_is_unknown_and_never_matches():
    assert not event_date_matches(_approx("between", "1850"), _range("1800", None))


def test_julian_calendar_dates_use_inclusive_bounds():
    # Julian 1800-01-01 is Gregorian 1800-01-12; bounds cover both readings.
    jul = _exact("1800-01-01", calendar="julian")
    assert event_date_matches(jul, _range("1800-01-12", "1800-01-12"))
    assert event_date_matches(jul, _range("1800-01-01", "1800-01-01"))
    assert not event_date_matches(jul, _range("1800-01-13", None))
    assert not event_date_matches(jul, _range(None, "1799-12-31"))


def test_julian_in_swedish_window_is_unknown_and_never_matches():
    jul = _exact("1705-05-05", calendar="julian")
    assert not event_date_matches(jul, _range("1700", "1710"))
    # The same date in the Gregorian calendar is readable.
    assert event_date_matches(_exact("1705-05-05"), _range("1700", "1710"))


def test_gregorian_date_not_shifted_by_julian_offset():
    assert not event_date_matches(_exact("1800-01-01"), _range("1800-01-02", None))
