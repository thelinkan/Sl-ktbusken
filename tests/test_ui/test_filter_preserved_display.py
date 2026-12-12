"""build_person_display_list output unchanged (task 13.6, Requirements 21.1-21.5, 25.5).

A small fixed project is turned into ``PersonDisplayInfo`` rows and every
field is pinned with literal expectations: names, title, occupation,
birth/death/marriage data, event types, parishes, clusters, DNA company ids
(sorted by company name, capped at 5), name records, lineage flags, residence
intervals, research counts, candidate indicator and the sort order.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import fields

from slaktbusken.model.dna import DnaCluster, DnaCompany, DnaProfile
from slaktbusken.model.event import DateValue, Event, Participant, PlaceRef
from slaktbusken.model.family import Family, FamilyPartner
from slaktbusken.model.merge_candidate import MergeCandidate
from slaktbusken.model.person import Name, Person
from slaktbusken.model.place import Place
from slaktbusken.model.project import ProjectData
from slaktbusken.model.research_case import ResearchCase, ResearchEntityLink
from slaktbusken.model.residence import Endpoint, ResidenceFact
from slaktbusken.services.candidate_index import CandidateIndex
from slaktbusken.services.research_index import ResearchCaseCounts, ResearchIndex
from slaktbusken.ui.person_list_panel import (
    PERSON_LIST_COLUMN_KEYS,
    PersonDisplayInfo,
    build_person_display_list,
)


def _d(value: str, precision: str) -> DateValue:
    return DateValue(value=value, precision=precision)


def _project() -> ProjectData:
    data = ProjectData()
    data.persons = [
        Person(
            id="p_anna",
            sex="F",
            names=[
                Name(type="birth", given="Anna Lisa*", surname="Berg"),
                Name(type="married", given="Anna", surname="Ek"),
            ],
            title="Fil.Dr",
            occupation="Lärare",
        ),
        Person(id="p_bo", sex="M", names=[Name(type="birth", given="Bo", surname="berg")]),
        Person(id="p_carl", sex="M", names=[Name(type="birth", given="Carl*", surname="Ahl")]),
        Person(id="p_dag", sex="M", names=[Name(type="birth", given="dag", surname="Berg")]),
        Person(id="p_nameless", sex="M", names=[]),
    ]
    data.places = [
        Place(id="pl_parish", type="parish", name="Alingsås"),
        Place(id="pl_church", type="church", name="Kyrkan", parent_place_id="pl_parish"),
        Place(id="pl_farm", type="farm", name="Gården"),
    ]
    data.events = [
        Event(
            id="e_birth",
            type="birth",
            participants=[Participant("p_anna", "principal")],
            date=_d("1850-03-04", "day"),
            place=PlaceRef(place_id="pl_church"),
        ),
        Event(
            id="e_death",
            type="death",
            participants=[Participant("p_anna", "principal")],
            date=_d("1920", "year"),
            place=PlaceRef(place_id="pl_parish"),
        ),
        Event(
            id="e_bo_birth",
            type="birth",
            participants=[Participant("p_bo", "principal")],
            date=None,
        ),
        Event(
            id="e_marriage",
            type="marriage",
            participants=[],
            date=_d("1875-06", "month"),
        ),
        Event(
            id="e_carl_flytt",
            type="flytt",
            participants=[Participant("p_carl", "principal")],
            place=PlaceRef(place_id="pl_farm"),
        ),
    ]
    data.families = [
        Family(
            id="f1",
            partners=[
                FamilyPartner("p_anna", "wife"),
                FamilyPartner("p_carl", "husband"),
            ],
            children=[],
            event_ids=["e_marriage"],
        )
    ]
    data.dna_companies = [
        DnaCompany(id="co_z", name="Zeta"),
        DnaCompany(id="co_a", name="alfa"),
        DnaCompany(id="co_m", name="Mitt"),
    ] + [DnaCompany(id=f"co_x{i}", name=f"Extra{i}") for i in range(1, 6)]
    data.dna_profiles = [
        DnaProfile(id="pr1", person_id="p_anna", company_id="co_z", test_type="autosomal"),
        DnaProfile(id="pr2", person_id="p_anna", company_id="co_a", test_type="autosomal"),
        DnaProfile(id="pr3", person_id="p_anna", company_id="co_z", test_type="y"),  # duplicate
        DnaProfile(id="pr4", person_id="p_anna", company_id="co_m", test_type="mt"),
    ] + [
        DnaProfile(id=f"prx{i}", person_id="p_bo", company_id=f"co_x{i}", test_type="autosomal")
        for i in range(1, 6)
    ] + [DnaProfile(id="pr_bo_z", person_id="p_bo", company_id="co_z", test_type="autosomal")]
    data.dna_clusters = [
        DnaCluster(id="c1", name="Nordmark", person_ids=["p_anna", "p_bo"]),
        DnaCluster(id="c2", name="östra släkten", person_ids=["p_anna"]),
        DnaCluster(id="c3", name="Alfa grenen", person_ids=["p_anna"]),
    ]
    data.residences = [
        ResidenceFact(
            id="r2",
            person_id="p_anna",
            place_id="pl_farm",
            start=Endpoint(earliest="1880", latest="1880", precision="year"),
            end=Endpoint(earliest="1890", latest="1890", precision="year"),
        ),
        ResidenceFact(
            id="r1",
            person_id="p_anna",
            place_id="pl_parish",
            start=Endpoint(earliest="1850", latest="1850", precision="year"),
            end=Endpoint(earliest="1879", latest="1879", precision="year"),
        ),
    ]
    data.research_cases = [
        ResearchCase(
            id="case1", title="A", status="open",
            primary_entity_ref=ResearchEntityLink("person", "p_anna"),
        ),
        ResearchCase(
            id="case2", title="B", status="closed",
            primary_entity_ref=ResearchEntityLink("person", "p_anna"),
        ),
        ResearchCase(
            id="case3", title="C", status="closed",
            primary_entity_ref=ResearchEntityLink("person", "p_bo"),
        ),
    ]
    data.merge_candidates = [
        MergeCandidate(id="mc1", person_1_id="p_anna", person_2_id="p_dag", assessment="confirmed"),
        MergeCandidate(id="mc2", person_1_id="p_bo", person_2_id="p_dag", assessment="rejected"),
    ]
    return data


def _build(data=None, **kwargs) -> dict[str, PersonDisplayInfo]:
    data = data or _project()
    rows = build_person_display_list(
        data.persons, data.events, data.places, data.families, data.dna_clusters,
        data.dna_profiles, data.dna_companies, residences=data.residences, **kwargs,
    )
    return {row.person_id: row for row in rows}


def _full(data=None) -> dict[str, PersonDisplayInfo]:
    data = data or _project()
    return _build(
        data,
        ancestor_ids={"p_bo"},
        descendant_ids={"p_carl"},
        research_index=ResearchIndex(data),
        candidate_index=CandidateIndex.build(data),
    )


class TestDisplayInfoShape:
    def test_person_display_info_field_names_and_order(self) -> None:
        assert [f.name for f in fields(PersonDisplayInfo)] == [
            "person_id", "given", "surname", "title", "birth_year", "death_year",
            "marriage_year", "event_types", "parish_names", "cluster_names",
            "tilltalsnamn_index", "sex", "occupation", "cluster_names_display",
            "dna_company_ids", "name_count", "all_names", "is_ancestor",
            "is_descendant", "birth_date", "birth_place", "death_date",
            "death_place", "residence_intervals", "research_counts",
            "candidate_colour", "candidate_kind",
        ]

    def test_column_keys_unchanged(self) -> None:
        assert PERSON_LIST_COLUMN_KEYS == (
            "name", "birth_date", "birth_place", "death_date", "death_place",
            "title", "occupation", "clusters", "dna", "boende", "research",
        )


class TestRowsLiteral:
    def test_sorted_by_surname_then_clean_given_and_nameless_skipped(self) -> None:
        rows = build_person_display_list(
            _project().persons, _project().events, _project().places
        )
        # surname lower: ahl < berg; given "Anna Lisa" < "Bo" < "dag" (case-insensitive)
        assert [r.person_id for r in rows] == ["p_carl", "p_anna", "p_bo", "p_dag"]

    def test_anna_row(self) -> None:
        r = _full()["p_anna"]
        assert r.given == "Anna Lisa"
        assert r.tilltalsnamn_index == 1
        assert r.surname == "Berg"
        assert r.sex == "F"
        assert r.title == "Fil.Dr"
        assert r.occupation == "Lärare"
        assert r.birth_year == "1850"
        assert r.birth_date == "1850-03-04"
        assert r.birth_place == "Kyrkan"
        assert r.death_year == "1920"
        assert r.death_date == "1920"
        assert r.death_place == "Alingsås"
        assert r.marriage_year == "1875"
        assert r.event_types == {"birth", "death", "marriage"}
        assert r.parish_names == {"alingsås"}
        assert r.cluster_names == {"nordmark", "östra släkten", "alfa grenen"}
        assert r.cluster_names_display == "Alfa grenen, Nordmark, östra släkten"
        assert r.name_count == 2
        assert r.all_names == [
            ("birth", "Anna Lisa*", "Berg"),
            ("married", "Anna", "Ek"),
        ]
        assert (r.is_ancestor, r.is_descendant) == (False, False)
        assert r.residence_intervals == "1850\u20131879; 1880\u20131890"
        assert r.research_counts == ResearchCaseCounts(non_closed=1, total=2)
        assert (r.candidate_colour, r.candidate_kind) == ("blue", "candidates")

    def test_bo_row(self) -> None:
        r = _full()["p_bo"]
        assert (r.given, r.surname, r.tilltalsnamn_index) == ("Bo", "berg", None)
        assert r.title == "" and r.occupation == ""
        # A birth event without a date gives "?" as year and an empty date.
        assert (r.birth_year, r.birth_date, r.birth_place) == ("?", "", "")
        assert (r.death_year, r.death_date, r.death_place) == ("", "", "")
        assert r.marriage_year == ""
        assert r.event_types == {"birth"}
        assert r.parish_names == set()
        assert r.cluster_names == {"nordmark"}
        assert r.cluster_names_display == "Nordmark"
        assert (r.is_ancestor, r.is_descendant) == (True, False)
        assert r.residence_intervals == ""
        assert r.research_counts == ResearchCaseCounts(non_closed=0, total=1)
        assert (r.candidate_colour, r.candidate_kind) == ("grey", "candidates")

    def test_carl_row_flytt_and_family_marriage(self) -> None:
        r = _full()["p_carl"]
        assert (r.given, r.surname, r.tilltalsnamn_index) == ("Carl", "Ahl", 0)
        assert r.event_types == {"flytt", "marriage"}
        assert r.marriage_year == "1875"
        assert r.birth_year == "" and r.death_year == ""
        assert r.parish_names == set()  # a farm is not a parish
        assert r.cluster_names == set() and r.cluster_names_display == ""
        assert (r.is_ancestor, r.is_descendant) == (False, True)
        assert r.research_counts == ResearchCaseCounts(0, 0)
        assert (r.candidate_colour, r.candidate_kind) == ("none", "")

    def test_dag_row_lowercase_given_and_grey_history_free_candidate(self) -> None:
        r = _full()["p_dag"]
        assert (r.given, r.surname) == ("dag", "Berg")
        assert r.event_types == set()
        assert r.name_count == 1 and r.all_names == [("birth", "dag", "Berg")]
        # confirmed candidate with p_anna wins over the rejected one
        assert (r.candidate_colour, r.candidate_kind) == ("blue", "candidates")

    def test_defaults_without_optional_indexes(self) -> None:
        r = _build()["p_anna"]
        assert r.research_counts == ResearchCaseCounts(0, 0)
        assert (r.candidate_colour, r.candidate_kind) == ("none", "")
        assert (r.is_ancestor, r.is_descendant) == (False, False)


class TestDnaCompanyIcons:
    def test_ids_distinct_and_sorted_by_company_name(self) -> None:
        # alfa < Mitt < Zeta (case-insensitive); co_z appears twice but once in the result
        assert _build()["p_anna"].dna_company_ids == ["co_a", "co_m", "co_z"]

    def test_capped_at_five_by_name_order(self) -> None:
        # p_bo has Extra1..Extra5 and Zeta; the first five by name are Extra1..Extra5
        assert _build()["p_bo"].dna_company_ids == [
            "co_x1", "co_x2", "co_x3", "co_x4", "co_x5"
        ]

    def test_no_profiles_gives_empty_list(self) -> None:
        assert _build()["p_carl"].dna_company_ids == []
