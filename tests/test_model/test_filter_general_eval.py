"""Tests for the General tab evaluation (extend-filter, task 4.2)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.event import Event, Participant
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import GeneralSettings
from slaktbusken.model.filtering.general_eval import filter_general
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData
from slaktbusken.model.source import Repository

_alpha = "abcåäöABCÅÄÖ"
_field_text = st.text(alphabet=_alpha + " *", max_size=10)
_search_text = st.text(alphabet=_alpha, min_size=1, max_size=3)
_names = st.lists(
    st.builds(
        Name,
        type=st.sampled_from(["birth", "married", "alias"]),
        given=st.text(alphabet=_alpha + " *", max_size=8),
        surname=st.text(alphabet=_alpha + " ", max_size=8),
    ),
    max_size=3,
)
_sex = st.sampled_from(["M", "F", "X", "U", "", "unknown", "m"])
_opt_text = st.one_of(st.none(), st.text(alphabet=_alpha + " ", max_size=12))


def _run(persons: list[Person], settings_: GeneralSettings, data: ProjectData | None = None) -> set[str]:
    data = data or ProjectData()
    data.persons = persons
    ctx = EvaluationContext(data)
    return filter_general(ctx, settings_, {p.id for p in persons})


def _person(pid="p1", sex="M", names=None, **kw) -> Person:
    return Person(id=pid, sex=sex, names=names if names is not None else [], **kw)


# ---------------------------------------------------------------------------
# Property 9
# ---------------------------------------------------------------------------


@settings(max_examples=200, deadline=None)
@given(
    names=_names,
    sex=_sex,
    given_text=_field_text,
    surname_text=_field_text,
    birth_text=_field_text,
    gender=st.sampled_from(["all", "M", "F", "X", "U"]),
)
def test_property_9_general_name_and_gender_matching(
    names, sex, given_text, surname_text, birth_text, gender
):
    """Feature: extend-filter, Property 9: General tab name and gender matching

    **Validates: Requirements 7.2, 7.3, 7.4, 7.6, 7.8, 7.9, 7.10, 7.12**
    """
    person = _person(sex=sex, names=names)
    result = _run(
        [person],
        GeneralSettings(given=given_text, surname=surname_text, birth_surname=birth_text, gender=gender),
    )

    g = given_text.strip().lower().replace("*", "")
    s = surname_text.strip().lower()
    b = birth_text.strip().lower()
    expected = True
    if g:
        expected &= any(g in n.given.replace("*", "").lower() for n in names)
    if s:
        expected &= any(s in n.surname.lower() for n in names)
    if b:
        expected &= any(n.type == "birth" and b in n.surname.lower() for n in names)
    if gender != "all":
        expected &= (sex if sex in ("M", "F", "X", "U") else "U") == gender
    assert (person.id in result) == expected


# ---------------------------------------------------------------------------
# Property 10
# ---------------------------------------------------------------------------


@settings(max_examples=200, deadline=None)
@given(
    title=_opt_text,
    occupation=_opt_text,
    notes=_opt_text,
    q_title=_field_text,
    q_occ=_field_text,
    q_notes=_field_text,
)
def test_property_10_title_occupation_notes_substring(title, occupation, notes, q_title, q_occ, q_notes):
    """Feature: extend-filter, Property 10: Title, Occupation and Notes are case-insensitive substrings on the person field only

    **Validates: Requirements 8.2, 8.4, 8.5, 8.6, 8.7, 25.1**
    """
    person = _person(title=title, occupation=occupation, notes=notes or "")
    # Other entities carry every search text; they must never cause a match.
    other = Event(
        id="e1",
        type="death",
        participants=[Participant(person_id="p1", role="principal")],
        cause_of_death=" ".join([q_title, q_occ, q_notes]),
    )
    data = ProjectData()
    data.events = [other]
    data.repositories = [Repository(id="r1", name="r", type="arkiv", notes=" ".join([q_title, q_occ, q_notes]))]
    result = _run(
        [person], GeneralSettings(title=q_title, occupation=q_occ, notes=q_notes), data
    )

    expected = True
    for query, value in ((q_title, title), (q_occ, occupation), (q_notes, notes)):
        q = query.strip().lower()
        if q:
            expected &= q in (value or "").lower()
    assert (person.id in result) == expected


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------


def test_neutral_settings_return_all_candidates():
    persons = [_person("a"), _person("b", names=[Name("birth", "X", "Y")])]
    assert _run(persons, GeneralSettings()) == {"a", "b"}


def test_whitespace_only_fields_apply_no_restriction():
    persons = [_person("a")]
    blank = GeneralSettings(
        given="  ", surname=" ", birth_surname="\t", title="  ", occupation=" ", notes="   "
    )
    assert _run(persons, blank) == {"a"}


def test_each_gender_option():
    persons = [
        _person("m", "M"),
        _person("f", "F"),
        _person("x", "X"),
        _person("u", "U"),
        _person("odd", "banana"),
        _person("empty", ""),
    ]
    assert _run(persons, GeneralSettings(gender="all")) == {"m", "f", "x", "u", "odd", "empty"}
    assert _run(persons, GeneralSettings(gender="M")) == {"m"}
    assert _run(persons, GeneralSettings(gender="F")) == {"f"}
    assert _run(persons, GeneralSettings(gender="X")) == {"x"}
    assert _run(persons, GeneralSettings(gender="U")) == {"u", "odd", "empty"}


def test_notes_match_person_notes_only():
    person = _person("a", notes="")
    data = ProjectData()
    data.events = [
        Event(
            id="e1",
            type="death",
            participants=[Participant(person_id="a", role="principal")],
            cause_of_death="needle",
        )
    ]
    data.repositories = [Repository(id="r1", name="r", type="arkiv", notes="needle")]
    assert _run([person], GeneralSettings(notes="needle"), data) == set()
    person.notes = "A NEEDLE here"
    assert _run([person], GeneralSettings(notes="needle"), data) == {"a"}


def test_title_and_occupation_substring_and_missing_values():
    persons = [
        _person("a", occupation="Blacksmith"),
        _person("b", occupation="goldSMITH"),
        _person("c", occupation=None),
        _person("d", occupation=""),
        _person("e", occupation="baker", title="Fil.Dr"),
    ]
    assert _run(persons, GeneralSettings(occupation="smith")) == {"a", "b"}
    assert _run(persons, GeneralSettings(title="fil")) == {"e"}


def test_call_name_asterisk_is_ignored():
    persons = [_person("a", names=[Name("birth", "Anna *Maria", "Berg")])]
    assert _run(persons, GeneralSettings(given="annamaria")) == set()
    assert _run(persons, GeneralSettings(given="Anna Maria")) == {"a"}
    assert _run(persons, GeneralSettings(given="*maria*")) == {"a"}
    assert _run(persons, GeneralSettings(given="*")) == {"a"}  # reduces to no restriction


def test_given_and_surname_may_be_satisfied_by_different_name_records():
    person = _person("a", names=[Name("birth", "Anna", "Berg"), Name("married", "Eva", "Ek")])
    assert _run([person], GeneralSettings(given="anna", surname="ek")) == {"a"}
    assert _run([person], GeneralSettings(given="anna", surname="zz")) == set()


def test_birth_surname_only_matches_birth_names():
    person = _person("a", names=[Name("birth", "Anna", "Berg"), Name("married", "Anna", "Ek")])
    assert _run([person], GeneralSettings(birth_surname="BERG")) == {"a"}
    assert _run([person], GeneralSettings(birth_surname="ek")) == set()


def test_person_without_names_excluded_by_name_fields():
    person = _person("a", names=[])
    assert _run([person], GeneralSettings(given="a")) == set()
    assert _run([person], GeneralSettings(surname="a")) == set()
    assert _run([person], GeneralSettings(birth_surname="a")) == set()


def test_fields_combine_with_and():
    persons = [
        _person("a", "M", [Name("birth", "Anna", "Berg")], occupation="smith", notes="x"),
        _person("b", "F", [Name("birth", "Anna", "Berg")], occupation="smith", notes="x"),
        _person("c", "M", [Name("birth", "Anna", "Berg")], occupation="baker", notes="x"),
    ]
    s = GeneralSettings(given="anna", surname="berg", gender="M", occupation="smith", notes="x")
    assert _run(persons, s) == {"a"}


def test_candidates_not_in_data_are_excluded_and_result_is_subset():
    data = ProjectData()
    data.persons = [_person("a", "M"), _person("b", "M")]
    ctx = EvaluationContext(data)
    assert filter_general(ctx, GeneralSettings(gender="M"), {"a", "ghost"}) == {"a"}

