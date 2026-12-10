"""Tests for residence_chronological (earliest to latest)."""

from __future__ import annotations

import pytest

from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.model.residence import Endpoint, ResidenceFact
from slaktbusken.services.residence_query import residence_chronological


def _place(pid: str, name: str) -> Place:
    return Place(id=pid, type="socken", name=name)


def _fact(rid: str, place: str, start=(None, None), end=(None, None), person="p1"):
    return ResidenceFact(
        id=rid,
        person_id=person,
        place_id=place,
        start=Endpoint(earliest=start[0], latest=start[1]),
        end=Endpoint(earliest=end[0], latest=end[1]),
    )


def _data(*facts: ResidenceFact) -> ProjectData:
    return ProjectData(
        project=ProjectMetadata(title="T"),
        persons=[Person(id="p1", sex="M", names=[Name(type="birth", given="A", surname="B")])],
        places=[_place(f"pl{i}", n) for i, n in enumerate("ABCDEFGH")]
        + [_place("torp", "Torp"), _place("hassela", "Hassela"),
           _place("ljusdal", "Ljusdal"), _place("forsa", "Forsa")],
        residences=list(facts),
    )


def _ids(data: ProjectData) -> list[str]:
    return [f.id for f in residence_chronological(data, "p1")]


def test_the_reported_case_is_in_time_order() -> None:
    # "Torp, senast 1871-1873-12-01" has no earliest start, only a latest one.
    data = _data(
        _fact("torp", "torp", start=(None, "1871"), end=("1873-12-01", "1873-12-01")),
        _fact("hassela", "hassela", start=("1847-03-30", "1847-03-30"),
              end=("1849-11-09", "1849-11-09")),
        _fact("ljusdal", "ljusdal", start=("1873-12-13", "1873-12-13"),
              end=("1877-11-10", "1877-11-10")),
        _fact("forsa", "forsa", start=("1877-11-10", "1877-11-10"), end=("1890", None)),
    )
    assert _ids(data) == ["hassela", "torp", "ljusdal", "forsa"]


def test_start_latest_is_used_when_start_earliest_is_missing() -> None:
    data = _data(
        _fact("late", "pl0", start=("1900", "1900")),
        _fact("by1850", "pl1", start=(None, "1850")),
        _fact("early", "pl2", start=("1800", "1800")),
    )
    assert _ids(data) == ["early", "by1850", "late"]


def test_end_date_places_a_residence_without_a_start() -> None:
    data = _data(
        _fact("ends1900", "pl0", end=("1900", "1900")),
        _fact("starts1850", "pl1", start=("1850", "1850")),
        _fact("ends1820", "pl2", end=(None, "1820")),
    )
    assert _ids(data) == ["ends1820", "starts1850", "ends1900"]


def test_undated_residences_come_last() -> None:
    data = _data(
        _fact("none", "pl0"),
        _fact("dated", "pl1", start=("1850", "1850")),
    )
    assert _ids(data) == ["dated", "none"]


def test_same_start_is_ordered_by_end_with_unknown_end_last() -> None:
    data = _data(
        _fact("open", "pl0", start=("1850", "1850")),
        _fact("long", "pl1", start=("1850", "1850"), end=("1870", "1870")),
        _fact("short", "pl2", start=("1850", "1850"), end=("1855", "1855")),
    )
    assert _ids(data) == ["short", "long", "open"]


def test_precision_year_month_day_orders_by_first_day() -> None:
    data = _data(
        _fact("b", "pl0", start=("1850-06", "1850-06")),
        _fact("a", "pl1", start=("1850", "1850")),
        _fact("c", "pl2", start=("1850-06-15", "1850-06-15")),
    )
    assert _ids(data) == ["a", "b", "c"]


def test_ties_use_place_name_then_id_and_the_order_is_stable() -> None:
    data = _data(
        _fact("z", "pl1", start=("1850", "1850")),   # place B
        _fact("y", "pl0", start=("1850", "1850")),   # place A
        _fact("x", "pl0", start=("1850", "1850")),   # place A, lower id
    )
    first = _ids(data)
    assert first == ["x", "y", "z"]
    assert _ids(data) == first


def test_malformed_dates_count_as_unknown_and_do_not_raise() -> None:
    data = _data(
        _fact("bad", "pl0", start=("18x0", "yesterday")),
        _fact("good", "pl1", start=("1850", "1850")),
    )
    assert _ids(data) == ["good", "bad"]


def test_only_the_persons_own_residences_and_no_mutation() -> None:
    mine = _fact("mine", "pl0", start=("1850", "1850"))
    other = _fact("other", "pl0", start=("1800", "1800"), person="p2")
    data = _data(other, mine)
    before = list(data.residences)
    assert _ids(data) == ["mine"]
    assert data.residences == before


def test_empty() -> None:
    assert residence_chronological(_data(), "p1") == []
