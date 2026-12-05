"""Unit tests for birth-date ordering of children (child_order)."""

from __future__ import annotations

from datetime import date

from slaktbusken.model.event import DateValue, Event, Participant
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.ui.views.child_order import (
    birth_sort_key,
    order_children_by_birth,
)


def _data(*events: Event) -> ProjectData:
    return ProjectData(
        project=ProjectMetadata(title="T", main_person_id="p1"),
        events=list(events),
    )


def _birth(event_id: str, date_value: DateValue | None, person_id: str = "p1") -> Event:
    return Event(
        id=event_id,
        type="birth",
        participants=[Participant(person_id=person_id, role="subject")],
        date=date_value,
    )


def _exact(value: str) -> DateValue:
    return DateValue(value=value, precision="day" if len(value) == 10 else "year")


def _approx(qualifier: str, value: str, value_to: str | None = None) -> DateValue:
    return DateValue(
        value=value, precision="approximate", qualifier=qualifier, value_to=value_to
    )


class TestBirthSortKey:
    def test_no_birth_event(self):
        data = _data()
        assert birth_sort_key(data, "p1") is None

    def test_only_other_event_types(self):
        death = Event(
            id="d1",
            type="death",
            participants=[Participant(person_id="p1", role="subject")],
            date=_exact("1950-01-01"),
        )
        assert birth_sort_key(_data(death), "p1") is None

    def test_birth_event_of_other_person_ignored(self):
        data = _data(_birth("e1", _exact("1910-05-03"), person_id="p2"))
        assert birth_sort_key(data, "p1") is None

    def test_birth_event_without_date(self):
        assert birth_sort_key(_data(_birth("e1", None)), "p1") is None

    def test_exact_date(self):
        data = _data(_birth("e1", _exact("1910-05-03")))
        assert birth_sort_key(data, "p1") == date(1910, 5, 3).toordinal()

    def test_exact_year_only_uses_first_day(self):
        data = _data(_birth("e1", _exact("1910")))
        assert birth_sort_key(data, "p1") == date(1910, 1, 1).toordinal()

    def test_range_uses_start(self):
        dv = _approx("between", "1900-05", "1900-08")
        assert birth_sort_key(_data(_birth("e1", dv)), "p1") == date(1900, 5, 1).toordinal()

    def test_about_uses_earliest_day(self):
        dv = _approx("about", "1850")
        assert birth_sort_key(_data(_birth("e1", dv)), "p1") == date(1850, 1, 1).toordinal()

    def test_before_has_open_start(self):
        dv = _approx("before", "1850")
        assert birth_sort_key(_data(_birth("e1", dv)), "p1") is None

    def test_unparsed_text(self):
        dv = DateValue(
            value="", precision="approximate", qualifier="unparsed",
            original_text="vid midsommar",
        )
        assert birth_sort_key(_data(_birth("e1", dv)), "p1") is None

    def test_last_dated_birth_event_wins(self):
        data = _data(
            _birth("e1", _exact("1910-01-01")),
            _birth("e2", _exact("1912-02-02")),
        )
        assert birth_sort_key(data, "p1") == date(1912, 2, 2).toordinal()

    def test_later_undated_birth_event_ignored(self):
        data = _data(
            _birth("e1", _exact("1910-01-01")),
            _birth("e2", None),
        )
        assert birth_sort_key(data, "p1") == date(1910, 1, 1).toordinal()

    def test_earlier_undated_birth_event_ignored(self):
        data = _data(
            _birth("e1", None),
            _birth("e2", _exact("1912-02-02")),
        )
        assert birth_sort_key(data, "p1") == date(1912, 2, 2).toordinal()


class TestOrderChildrenByBirth:
    def test_goete_before_greta(self):
        data = _data(
            _birth("e1", _exact("1914-03-01"), person_id="greta"),
            _birth("e2", _exact("1910-06-15"), person_id="goete"),
        )
        ordered = order_children_by_birth(
            ["greta", "goete"], lambda pid: birth_sort_key(data, pid)
        )
        assert ordered == ["goete", "greta"]

    def test_undated_last(self):
        keys = {"a": None, "b": 5, "c": None, "d": 2}
        assert order_children_by_birth(list(keys), keys.get) == ["d", "b", "a", "c"]

    def test_ties_keep_input_order(self):
        keys = {"a": 3, "b": 1, "c": 3, "d": 1, "e": None, "f": None}
        assert order_children_by_birth(list(keys), keys.get) == [
            "b", "d", "a", "c", "e", "f",
        ]

    def test_empty(self):
        assert order_children_by_birth([], lambda x: 1) == []

    def test_single_item(self):
        assert order_children_by_birth(["a"], lambda x: None) == ["a"]
        assert order_children_by_birth(["a"], lambda x: 7) == ["a"]

    def test_input_not_modified_and_new_list_returned(self):
        items = ["c", "a", "b"]
        keys = {"a": 1, "b": 2, "c": 3}
        result = order_children_by_birth(items, keys.get)
        assert items == ["c", "a", "b"]
        assert result == ["a", "b", "c"]
        assert result is not items

    def test_key_of_called_exactly_once_per_item(self):
        keys = {"a": 3, "b": None, "c": 1, "d": 3}
        calls: list[str] = []

        def key_of(item: str):
            calls.append(item)
            return keys[item]

        order_children_by_birth(list(keys), key_of)
        assert sorted(calls) == sorted(keys)
        assert len(calls) == len(keys)
