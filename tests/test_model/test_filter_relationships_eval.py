"""Tests for the Relationships tab evaluation (extend-filter, task 4.9)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import (
    PersonRelationFilter,
    RelationshipSettings,
)
from slaktbusken.model.filtering.relationships_eval import filter_relationships
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData

PERSON_IDS = [f"p{i}" for i in range(6)]
LINK_TYPES = ["biological", "adoptive", "foster", "step", "legal", "unknown_donor"]


def _person(pid: str) -> Person:
    return Person(id=pid, sex="unknown", names=[Name(type="birth", given=pid, surname="S")])


def _family(
    fid: str,
    links: list[tuple[str, str | None, str]],
    partners: list[str] | None = None,
) -> Family:
    return Family(
        id=fid,
        partners=[FamilyPartner(p, "partner") for p in (partners or [])],
        children=sorted({c for c, _, _ in links}),
        parent_child_links=[ParentChildLink(c, p, t) for c, p, t in links],
    )


def _ctx(families: list[Family], persons: list[str] | None = None) -> EvaluationContext:
    data = ProjectData()
    ids = persons if persons is not None else _ids_in(families)
    data.persons = [_person(p) for p in ids]
    data.families = families
    return EvaluationContext(data)


def _ids_in(families: list[Family]) -> list[str]:
    ids: set[str] = set()
    for fam in families:
        ids.update(p.person_id for p in fam.partners)
        for link in fam.parent_child_links:
            ids.add(link.child_id)
            if link.parent_id is not None:
                ids.add(link.parent_id)
    return sorted(ids)


def _run(
    families: list[Family],
    settings_: RelationshipSettings,
    persons: list[str] | None = None,
    candidates: set[str] | None = None,
) -> set[str]:
    ctx = _ctx(families, persons)
    cands = candidates if candidates is not None else set(ctx.known_person_ids)
    return filter_relationships(ctx, settings_, cands)


# ---------------------------------------------------------------------------
# Naive reference implementation (works directly on the link records)
# ---------------------------------------------------------------------------


def _all_links(families: list[Family]) -> list[tuple[str, str, str]]:
    """(child, parent, type) for links with a parent id."""
    return [
        (link.child_id, link.parent_id, link.parentage_type)
        for fam in families
        for link in fam.parent_child_links
        if link.parent_id is not None
    ]


def _ref_bio_parents(families: list[Family], pid: str) -> set[str]:
    return {p for c, p, t in _all_links(families) if c == pid and t == "biological"}


def _ref_children(families: list[Family], pid: str) -> set[str]:
    return {c for c, p, _ in _all_links(families) if p == pid}


def _ref_partners(families: list[Family], pid: str) -> set[str]:
    result: set[str] = set()
    for fam in families:
        members = {p.person_id for p in fam.partners}
        if pid in members:
            result |= members
    result.discard(pid)
    return result


def _ref_siblings(families: list[Family], pid: str) -> set[str]:
    links = _all_links(families)
    parents = {p for c, p, _ in links if c == pid}
    return {c for c, p, _ in links if p in parents} - {pid}


def _ref_bio_siblings(families: list[Family], pid: str) -> set[str]:
    links = _all_links(families)
    parents = {p for c, p, t in links if c == pid and t == "biological"}
    return {c for c, p, t in links if p in parents and t == "biological"} - {pid}


def _ref_reach(
    families: list[Family], start: str, types: set[str], up: bool
) -> set[str]:
    reached = {start}
    changed = True
    while changed:
        changed = False
        for child, parent, ltype in _all_links(families):
            if ltype not in types:
                continue
            src, dst = (child, parent) if up else (parent, child)
            if src in reached and dst not in reached:
                reached.add(dst)
                changed = True
    return reached


def _types(adoptive: bool, foster: bool) -> set[str]:
    return {"biological"} | ({"adoptive"} if adoptive else set()) | ({"foster"} if foster else set())


def _count_ok(option: str, count: int) -> bool:
    return {
        "has_both": count >= 2,
        "missing_exactly_one": count == 1,
        "missing_at_least_one": count <= 1,
        "missing_both": count == 0,
    }[option]


def _has_ok(option: str, count: int) -> bool:
    return count > 0 if option == "has" else count == 0


def _siblings_ok(families: list[Family], pid: str, option: str) -> bool:
    if option == "all":
        return True
    if option == "has_biological":
        return len(_ref_bio_siblings(families, pid)) > 0
    return _has_ok(option, len(_ref_siblings(families, pid)))


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_pid = st.sampled_from(PERSON_IDS)


@st.composite
def _families(draw) -> list[Family]:
    count = draw(st.integers(0, 5))
    result = []
    for i in range(count):
        links = draw(
            st.lists(
                st.tuples(_pid, st.one_of(_pid, st.none()), st.sampled_from(LINK_TYPES)).filter(
                    lambda t: t[0] != t[1]
                ),
                max_size=5,
            )
        )
        partners = draw(st.lists(_pid, max_size=3))
        result.append(_family(f"f{i}", links, partners))
    return result


_bio_option = st.sampled_from(
    ["all", "has_both", "missing_exactly_one", "missing_at_least_one", "missing_both"]
)
_has_option = st.sampled_from(["all", "has", "missing"])
_siblings_option = st.sampled_from(["all", "has_biological", "has", "missing"])


# ---------------------------------------------------------------------------
# Property 18
# ---------------------------------------------------------------------------


@settings(max_examples=150, deadline=None)
@given(
    families=_families(),
    bio=_bio_option,
    children=_has_option,
    partners=_has_option,
    siblings=_siblings_option,
)
def test_property_18_one_hop_relationships_match_graph(
    families, bio, children, partners, siblings
) -> None:
    """Feature: extend-filter, Property 18: Biological_Parents, Children, Partners and Siblings reflect the relationship graph.

    **Validates: Requirements 16.2, 16.3, 16.4, 16.5, 16.7, 16.8, 16.9, 16.12**
    """
    cfg = RelationshipSettings(
        biological_parents=bio, children=children, partners=partners, siblings=siblings
    )
    ctx = _ctx(families, PERSON_IDS)
    actual = filter_relationships(ctx, cfg, set(PERSON_IDS))

    expected = set()
    for pid in PERSON_IDS:
        if bio != "all" and not _count_ok(bio, len(_ref_bio_parents(families, pid))):
            continue
        if children != "all" and not _has_ok(children, len(_ref_children(families, pid))):
            continue
        if partners != "all" and not _has_ok(partners, len(_ref_partners(families, pid))):
            continue
        if not _siblings_ok(families, pid, siblings):
            continue
        expected.add(pid)
    assert actual == expected


# ---------------------------------------------------------------------------
# Property 19
# ---------------------------------------------------------------------------


@settings(max_examples=150, deadline=None)
@given(
    families=_families(),
    start=st.sampled_from(PERSON_IDS + ["unknown"]),
    adoptive=st.booleans(),
    foster=st.booleans(),
    ancestors=st.booleans(),
)
def test_property_19_traversal_is_type_aware_start_inclusive_cycle_safe(
    families, start, adoptive, foster, ancestors
) -> None:
    """Feature: extend-filter, Property 19: Ancestor/Descendant traversal is type-aware, start-inclusive, deduplicated and cycle-safe.

    **Validates: Requirements 17.4, 17.5, 17.6, 17.7, 17.8, 17.9, 17.10, 17.11, 17.12, 17.13**
    """
    relation = PersonRelationFilter(person_id=start, include_adoptive=adoptive, include_foster=foster)
    cfg = (
        RelationshipSettings(ancestor_filter=relation)
        if ancestors
        else RelationshipSettings(descendant_filter=relation)
    )
    actual = _run(families, cfg, persons=PERSON_IDS)
    if start == "unknown":
        assert actual == set()
    else:
        assert actual == _ref_reach(families, start, _types(adoptive, foster), ancestors)
        assert start in actual


@settings(max_examples=100, deadline=None)
@given(
    families=_families(),
    a=_pid,
    b=_pid,
    a_flags=st.tuples(st.booleans(), st.booleans()),
    b_flags=st.tuples(st.booleans(), st.booleans()),
)
def test_property_19_ancestor_and_descendant_filters_intersect(
    families, a, b, a_flags, b_flags
) -> None:
    """Feature: extend-filter, Property 19: Ancestor/Descendant traversal is type-aware, start-inclusive, deduplicated and cycle-safe.

    **Validates: Requirements 17.4, 17.12, 25.3**
    """
    cfg = RelationshipSettings(
        ancestor_filter=PersonRelationFilter(b, *b_flags),
        descendant_filter=PersonRelationFilter(a, *a_flags),
    )
    expected = _ref_reach(families, a, _types(*a_flags), False) & _ref_reach(
        families, b, _types(*b_flags), True
    )
    assert _run(families, cfg, persons=PERSON_IDS) == expected


# ---------------------------------------------------------------------------
# Unit tests: Biological Parents options
# ---------------------------------------------------------------------------


def _parent_families(n_bio: int) -> list[Family]:
    parents = ["m", "f"][:n_bio]
    return [_family("f1", [("kid", p, "biological") for p in parents] or [("kid", None, "biological")])]


_BIO_EXPECTED = {
    "has_both": {2: True, 1: False, 0: False},
    "missing_exactly_one": {2: False, 1: True, 0: False},
    "missing_at_least_one": {2: False, 1: True, 0: True},
    "missing_both": {2: False, 1: False, 0: True},
}


@pytest.mark.parametrize("option", list(_BIO_EXPECTED))
@pytest.mark.parametrize("count", [0, 1, 2])
def test_biological_parents_options(option: str, count: int) -> None:
    result = _run(_parent_families(count), RelationshipSettings(biological_parents=option),
                  candidates={"kid"})
    assert (result == {"kid"}) is _BIO_EXPECTED[option][count]


def test_adoptive_and_foster_parents_do_not_count_as_biological() -> None:
    fams = [_family("f", [("kid", "a", "adoptive"), ("kid", "b", "foster"), ("kid", "c", "step")])]
    assert _run(fams, RelationshipSettings(biological_parents="missing_both"),
                candidates={"kid"}) == {"kid"}
    assert _run(fams, RelationshipSettings(biological_parents="has_both"),
                candidates={"kid"}) == set()


def test_same_biological_parent_in_two_families_counts_once() -> None:
    fams = [_family("f1", [("kid", "m", "biological")]), _family("f2", [("kid", "m", "biological")])]
    assert _run(fams, RelationshipSettings(biological_parents="missing_exactly_one"),
                candidates={"kid"}) == {"kid"}


def test_children_partners_siblings_has_and_missing() -> None:
    fams = [
        _family("f1", [("kid", "m", "adoptive"), ("sib", "m", "biological")], partners=["m", "d"]),
    ]
    all_ids = {"m", "d", "kid", "sib"}
    assert _run(fams, RelationshipSettings(children="has")) == {"m"}
    assert _run(fams, RelationshipSettings(children="missing")) == all_ids - {"m"}
    assert _run(fams, RelationshipSettings(partners="has")) == {"m", "d"}
    assert _run(fams, RelationshipSettings(partners="missing")) == {"kid", "sib"}
    assert _run(fams, RelationshipSettings(siblings="has")) == {"kid", "sib"}
    assert _run(fams, RelationshipSettings(siblings="missing")) == {"m", "d"}


def test_half_siblings_count_as_siblings() -> None:
    fams = [
        _family("f1", [("a", "mum", "biological"), ("b", "mum", "biological")]),
        _family("f2", [("a", "dad", "biological"), ("c", "dad", "biological")]),
    ]
    assert _run(fams, RelationshipSettings(siblings="has")) == {"a", "b", "c"}
    assert _run(fams, RelationshipSettings(siblings="missing")) == {"mum", "dad"}


def test_has_biological_siblings_full_and_half() -> None:
    fams = [
        _family("f1", [("a", "mum", "biological"), ("b", "mum", "biological")]),
        _family("f2", [("a", "dad", "biological"), ("c", "dad", "biological")]),
    ]
    assert _run(fams, RelationshipSettings(siblings="has_biological")) == {"a", "b", "c"}


@pytest.mark.parametrize("ptype", ["adoptive", "foster"])
def test_shared_non_biological_parent_is_not_biological_sibling(ptype: str) -> None:
    fams = [_family("f", [("a", "p", ptype), ("b", "p", ptype)])]
    assert _run(fams, RelationshipSettings(siblings="has_biological")) == set()
    assert _run(fams, RelationshipSettings(siblings="has")) == {"a", "b"}


def test_parent_biological_for_one_and_adoptive_for_other_is_not_biological_sibling() -> None:
    fams = [_family("f", [("a", "p", "biological"), ("b", "p", "adoptive")])]
    assert _run(fams, RelationshipSettings(siblings="has_biological")) == set()
    assert _run(fams, RelationshipSettings(siblings="has")) == {"a", "b"}
    assert _run(fams, RelationshipSettings(siblings="missing")) == {"p"}


def test_has_biological_excludes_person_without_siblings_and_self() -> None:
    fams = [_family("f", [("only", "mum", "biological")])]
    assert _run(fams, RelationshipSettings(siblings="has_biological")) == set()


def test_person_is_not_own_sibling() -> None:
    fams = [_family("f", [("only", "mum", "biological")])]
    assert _run(fams, RelationshipSettings(siblings="missing")) == {"mum", "only"}


def test_neutral_settings_return_candidates_unchanged() -> None:
    fams = [_family("f", [("kid", "mum", "biological")])]
    assert _run(fams, RelationshipSettings(), candidates={"kid", "ghost"}) == {"kid", "ghost"}


def test_independent_checkboxes() -> None:
    fams = [
        _family("f1", [("kid", "bio", "biological"), ("kid", "adopter", "adoptive")]),
        _family("f2", [("kid", "fosterer", "foster")]),
    ]

    def anc(adoptive: bool, foster: bool) -> set[str]:
        cfg = RelationshipSettings(ancestor_filter=PersonRelationFilter("kid", adoptive, foster))
        return _run(fams, cfg)

    assert anc(False, False) == {"kid", "bio"}
    assert anc(True, False) == {"kid", "bio", "adopter"}
    assert anc(False, True) == {"kid", "bio", "fosterer"}
    assert anc(True, True) == {"kid", "bio", "adopter", "fosterer"}


# ---------------------------------------------------------------------------
# Unit tests: ancestors / descendants
# ---------------------------------------------------------------------------


def _chain() -> list[Family]:
    # great -> grand -> parent -> kid
    return [
        _family("f1", [("kid", "parent", "biological")]),
        _family("f2", [("parent", "grand", "biological")]),
        _family("f3", [("grand", "great", "biological")]),
    ]


def test_descendants_of_a_who_are_ancestors_of_b() -> None:
    fams = _chain() + [_family("f4", [("side", "grand", "biological")])]
    cfg = RelationshipSettings(
        descendant_filter=PersonRelationFilter("great"),
        ancestor_filter=PersonRelationFilter("kid"),
    )
    assert _run(fams, cfg) == {"great", "grand", "parent", "kid"}
    cfg = RelationshipSettings(
        descendant_filter=PersonRelationFilter("grand"),
        ancestor_filter=PersonRelationFilter("kid"),
    )
    assert _run(fams, cfg) == {"grand", "parent", "kid"}


def test_start_person_excluded_by_another_condition() -> None:
    cfg = RelationshipSettings(
        ancestor_filter=PersonRelationFilter("kid"), children="has"
    )
    # kid has no children, so it is dropped even though it is its own ancestor.
    assert _run(_chain(), cfg) == {"parent", "grand", "great"}


def test_start_person_excluded_when_not_candidate() -> None:
    cfg = RelationshipSettings(ancestor_filter=PersonRelationFilter("kid"))
    assert _run(_chain(), cfg, candidates={"parent", "grand", "stranger"}) == {"parent", "grand"}


def test_pedigree_collapse_yields_each_person_once() -> None:
    fams = [
        _family("f1", [("child", "mother", "biological"), ("child", "father", "biological")]),
        _family("f2", [("mother", "common", "biological"), ("father", "common", "biological")]),
    ]
    cfg = RelationshipSettings(ancestor_filter=PersonRelationFilter("child"))
    assert _run(fams, cfg) == {"child", "mother", "father", "common"}


def test_circular_relationship_terminates() -> None:
    fams = [
        _family("f1", [("a", "b", "biological")]),
        _family("f2", [("b", "c", "biological")]),
        _family("f3", [("c", "a", "biological")]),
    ]
    for cfg in (
        RelationshipSettings(ancestor_filter=PersonRelationFilter("a")),
        RelationshipSettings(descendant_filter=PersonRelationFilter("a")),
    ):
        assert _run(fams, cfg) == {"a", "b", "c"}


def test_unknown_selected_person_yields_empty_result() -> None:
    for cfg in (
        RelationshipSettings(ancestor_filter=PersonRelationFilter("ghost")),
        RelationshipSettings(descendant_filter=PersonRelationFilter("ghost")),
    ):
        assert _run(_chain(), cfg) == set()


# ---------------------------------------------------------------------------
# Requirement 25.6 combinations involving relationships
# ---------------------------------------------------------------------------


def test_ancestors_lacking_at_least_one_biological_parent() -> None:
    fams = [
        _family("f1", [("kid", "mum", "biological"), ("kid", "dad", "biological")]),
        _family("f2", [("mum", "gm", "biological"), ("mum", "gf", "biological")]),
        _family("f3", [("dad", "gdad", "biological")]),
    ]
    cfg = RelationshipSettings(
        biological_parents="missing_at_least_one",
        ancestor_filter=PersonRelationFilter("kid"),
    )
    # kid has both parents, mum has both; dad has one; gm/gf/gdad have none.
    assert _run(fams, cfg) == {"dad", "gm", "gf", "gdad"}


def test_descendants_with_children_and_partner() -> None:
    fams = [
        _family("f1", [("kid", "root", "biological")], partners=["root", "spouse"]),
        _family("f2", [("grandkid", "kid", "biological")]),
    ]
    cfg = RelationshipSettings(
        descendant_filter=PersonRelationFilter("root"), children="has", partners="has"
    )
    assert _run(fams, cfg) == {"root"}
