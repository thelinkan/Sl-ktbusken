"""Tests for DNA and Clusters evaluation (extend-filter, task 4.11)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.dna import DnaCluster, DnaMatch, DnaProfile
from slaktbusken.model.filtering.dna_eval import filter_dna_clusters
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import DnaClusterSettings
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData


def _person(pid: str) -> Person:
    return Person(id=pid, sex="unknown", names=[Name(type="birth", given=pid, surname="S")])


def _profile(pid: str, person_id: str) -> DnaProfile:
    return DnaProfile(id=pid, person_id=person_id, company_id="c", test_type="autosomal")


def _match(mid: str, p1: str, p2: str) -> DnaMatch:
    return DnaMatch(id=mid, profile1_id=p1, profile2_id=p2)


def _project(
    persons: list[str],
    profiles: list[DnaProfile] | None = None,
    matches: list[DnaMatch] | None = None,
    clusters: list[DnaCluster] | None = None,
) -> ProjectData:
    data = ProjectData()
    data.persons = [_person(p) for p in persons]
    data.dna_profiles = profiles or []
    data.dna_matches = matches or []
    data.dna_clusters = clusters or []
    return data


def _run(data: ProjectData, settings_: DnaClusterSettings, candidates=None) -> set[str]:
    cands = {p.id for p in data.persons} if candidates is None else set(candidates)
    return filter_dna_clusters(EvaluationContext(data), settings_, cands)


# ---------------------------------------------------------------------------
# Property 20
# ---------------------------------------------------------------------------

PERSONS = ["p0", "p1", "p2", "p3", "p4"]


@st.composite
def _dna_worlds(draw):
    # (profile id, owner) with possibly several profiles per person
    owners = draw(st.lists(st.sampled_from(PERSONS), max_size=8))
    profiles = [_profile(f"d{i}", owner) for i, owner in enumerate(owners)]
    ids = [p.id for p in profiles]
    pairs = (
        draw(st.lists(st.tuples(st.sampled_from(ids), st.sampled_from(ids)), max_size=12))
        if ids
        else []
    )
    matches = [_match(f"m{i}", a, b) for i, (a, b) in enumerate(pairs)]
    selected = draw(st.sampled_from(PERSONS))
    return profiles, matches, selected


@settings(max_examples=100, deadline=None)
@given(world=_dna_worlds())
def test_property_20_dna_match_includes_selected_and_matched_once(world) -> None:
    """Feature: extend-filter, Property 20: DNA_Match_Filter includes the selected
    person and every DNA-matched person exactly once.

    **Validates: Requirements 18.6, 18.7, 18.8, 18.9, 18.11, 25.4**
    """
    profiles, matches, selected = world
    data = _project(PERSONS, profiles, matches)

    # Naive reference over both slots.
    owner = {p.id: p.person_id for p in profiles}
    own = {p.id for p in profiles if p.person_id == selected}
    expected = {selected}
    for m in matches:
        if m.profile1_id in own:
            expected.add(owner[m.profile2_id])
        if m.profile2_id in own:
            expected.add(owner[m.profile1_id])

    result = filter_dna_clusters(
        EvaluationContext(data),
        DnaClusterSettings(dna_match_person_id=selected),
        set(PERSONS),
    )
    # A selected person without profiles yields the empty set (offered only with a profile).
    if not own:
        assert result == set()
    else:
        assert result == expected
        assert isinstance(result, set)


# ---------------------------------------------------------------------------
# Profile existence
# ---------------------------------------------------------------------------


def test_profile_has_and_missing() -> None:
    data = _project(["a", "b", "c"], [_profile("d1", "a"), _profile("d2", "a"), _profile("d3", "b")])
    assert _run(data, DnaClusterSettings(profile_existence="has")) == {"a", "b"}
    assert _run(data, DnaClusterSettings(profile_existence="missing")) == {"c"}
    assert _run(data, DnaClusterSettings()) == {"a", "b", "c"}


def test_person_with_several_profiles_included_once() -> None:
    data = _project(["a", "b"], [_profile("d1", "a"), _profile("d2", "a"), _profile("d3", "b")],
                    [_match("m1", "d1", "d3"), _match("m2", "d2", "d3"), _match("m3", "d3", "d1")])
    settings_ = DnaClusterSettings(dna_match_person_id="b")
    assert _run(data, settings_) == {"a", "b"}


# ---------------------------------------------------------------------------
# DNA match
# ---------------------------------------------------------------------------


def test_match_in_both_directions() -> None:
    data = _project(
        ["a", "b", "c", "d"],
        [_profile("da", "a"), _profile("db", "b"), _profile("dc", "c"), _profile("dd", "d")],
        [_match("m1", "da", "db"), _match("m2", "dc", "da")],
    )
    assert _run(data, DnaClusterSettings(dna_match_person_id="a")) == {"a", "b", "c"}
    assert _run(data, DnaClusterSettings(dna_match_person_id="b")) == {"a", "b"}
    assert _run(data, DnaClusterSettings(dna_match_person_id="c")) == {"a", "c"}


def test_selected_person_without_matches_gives_only_self() -> None:
    data = _project(["a", "b"], [_profile("da", "a"), _profile("db", "b")])
    assert _run(data, DnaClusterSettings(dna_match_person_id="a")) == {"a"}


def test_selected_person_without_profile_gives_empty() -> None:
    data = _project(["a", "b"], [_profile("db", "b")])
    assert _run(data, DnaClusterSettings(dna_match_person_id="a")) == set()


def test_selected_person_excluded_when_not_a_candidate() -> None:
    data = _project(
        ["a", "b"],
        [_profile("da", "a"), _profile("db", "b")],
        [_match("m1", "da", "db")],
    )
    # Another condition (candidate set) already removed the selected person.
    assert _run(data, DnaClusterSettings(dna_match_person_id="a"), {"b"}) == {"b"}
    assert _run(data, DnaClusterSettings(dna_match_person_id="a"), set()) == set()
    # Alone with no match: excluded entirely.
    solo = _project(["a", "b"], [_profile("da", "a")])
    assert _run(solo, DnaClusterSettings(dna_match_person_id="a"), {"b"}) == set()


def test_selected_person_excluded_by_profile_setting() -> None:
    data = _project(["a", "b"], [_profile("da", "a"), _profile("db", "b")], [_match("m1", "da", "db")])
    settings_ = DnaClusterSettings(profile_existence="missing", dna_match_person_id="a")
    assert _run(data, settings_) == set()


# ---------------------------------------------------------------------------
# Cluster filter
# ---------------------------------------------------------------------------


def _clusters() -> list[DnaCluster]:
    return [
        DnaCluster(id="k1", name="Alpha Gren", person_ids=["a", "b"]),
        DnaCluster(id="k2", name="beta", person_ids=["b", "c"]),
        DnaCluster(id="k3", name="", person_ids=["d"]),
    ]


def test_cluster_filter_case_insensitive_substring() -> None:
    data = _project(["a", "b", "c", "d", "e"], clusters=_clusters())
    assert _run(data, DnaClusterSettings(cluster_name="ALPHA")) == {"a", "b"}
    assert _run(data, DnaClusterSettings(cluster_name="et")) == {"b", "c"}
    assert _run(data, DnaClusterSettings(cluster_name="zzz")) == set()
    assert _run(data, DnaClusterSettings(cluster_name="  ")) == {"a", "b", "c", "d", "e"}


def test_cluster_filter_matches_old_filter_persons() -> None:
    from slaktbusken.ui.person_list_panel import (
        PersonDisplayInfo,
        get_person_cluster_names,
    )
    from tests.test_model.legacy_filter_oracle import FilterCriteria, filter_persons

    data = _project(["a", "b", "c", "d", "e"], clusters=_clusters())
    infos = [
        PersonDisplayInfo(
            person_id=p.id, given="", surname="", title="", birth_year="",
            death_year="", marriage_year="", event_types=set(), parish_names=set(),
            cluster_names=get_person_cluster_names(p, data.dna_clusters),
        )
        for p in data.persons
    ]
    for needle in ["alpha", "BETA", "a", "gren", "x", " beta ", "", "e"]:
        old = {i.person_id for i in filter_persons(infos, FilterCriteria(cluster=needle))}
        assert _run(data, DnaClusterSettings(cluster_name=needle)) == old, needle


# ---------------------------------------------------------------------------
# Combination
# ---------------------------------------------------------------------------


def test_combination_with_other_tab_filter_and_dna_settings() -> None:
    data = _project(
        ["a", "b", "c"],
        [_profile("da", "a"), _profile("db", "b"), _profile("dc", "c")],
        [_match("m1", "da", "db"), _match("m2", "da", "dc")],
        [DnaCluster(id="k", name="Rot", person_ids=["a", "b"])],
    )
    # Candidates as produced by another tab's filter (c removed).
    other_tab = {"a", "b"}
    settings_ = DnaClusterSettings(
        profile_existence="has", dna_match_person_id="a", cluster_name="rot"
    )
    assert _run(data, settings_, other_tab) == {"a", "b"}
    assert _run(data, settings_, {"b", "c"}) == {"b"}
