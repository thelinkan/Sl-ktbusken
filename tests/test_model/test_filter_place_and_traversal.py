"""Unit tests for PlaceHierarchyIndex and relationship traversal (extend-filter)."""

from __future__ import annotations

from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.filtering.place_hierarchy import PlaceHierarchyIndex
from slaktbusken.model.filtering.relationship_traversal import (
    ANCESTORS,
    DESCENDANTS,
    biological_parents,
    children,
    parentage_types_for,
    biological_siblings,
    siblings,
    traverse,
)
from slaktbusken.model.project import ProjectData
from slaktbusken.relationship.graph_builder import build_relationship_graph

BIO = parentage_types_for()


def _place(place_id: str, parent: str | None = None, name: str = "X"):
    from slaktbusken.model.place import Place

    return Place(id=place_id, type="ort", name=name, parent_place_id=parent)


def _family(fid: str, links: list[tuple[str, str | None, str]]) -> Family:
    return Family(
        id=fid,
        partners=[],
        children=[c for c, _, _ in links],
        parent_child_links=[ParentChildLink(c, p, t) for c, p, t in links],
    )


def _graph(*families: Family):
    data = ProjectData()
    data.families = list(families)
    return build_relationship_graph(data)


# ---------------------------------------------------------------------------
# PlaceHierarchyIndex
# ---------------------------------------------------------------------------


def test_place_cycle_terminates() -> None:
    index = PlaceHierarchyIndex([_place("a", "c"), _place("b", "a"), _place("c", "b")])
    assert index.descendants("a") == {"a", "b", "c"}


def test_place_self_parent_terminates() -> None:
    assert PlaceHierarchyIndex([_place("a", "a")]).descendants("a") == {"a"}


def test_descendants_at_several_depths() -> None:
    index = PlaceHierarchyIndex(
        [
            _place("land"),
            _place("lan", "land"),
            _place("socken", "lan"),
            _place("by", "socken"),
            _place("other"),
        ]
    )
    assert index.descendants("land") == {"land", "lan", "socken", "by"}
    assert index.descendants("socken") == {"socken", "by"}
    assert index.descendants("by") == {"by"}


def test_identical_names_different_ids_stay_distinct() -> None:
    index = PlaceHierarchyIndex(
        [
            _place("p1", None, "Hammar"),
            _place("p2", None, "Hammar"),
            _place("c1", "p1", "Gård"),
            _place("c2", "p2", "Gård"),
        ]
    )
    assert index.descendants("p1") == {"p1", "c1"}
    assert index.descendants("p2") == {"p2", "c2"}


def test_unknown_place_returns_empty_set() -> None:
    assert PlaceHierarchyIndex([_place("a")]).descendants("missing") == set()


# ---------------------------------------------------------------------------
# Traversal
# ---------------------------------------------------------------------------


def _three_generations():
    return _graph(
        _family("f1", [("child", "parent", "biological")]),
        _family("f2", [("parent", "grand", "biological")]),
        _family("f3", [("grand", "great", "biological")]),
    )


def test_ancestors_three_generations_include_start() -> None:
    graph = _three_generations()
    assert traverse(graph, "child", ANCESTORS, BIO) == {"child", "parent", "grand", "great"}


def test_descendants_three_generations_include_start() -> None:
    graph = _three_generations()
    assert traverse(graph, "great", DESCENDANTS, BIO) == {"great", "grand", "parent", "child"}


def test_start_person_without_relatives_returns_only_start() -> None:
    assert traverse(_three_generations(), "nobody", ANCESTORS, BIO) == {"nobody"}


def test_pedigree_collapse_terminates_with_distinct_persons() -> None:
    # Cousins marry: "common" is an ancestor of "child" through both parents.
    graph = _graph(
        _family("f1", [("child", "mother", "biological"), ("child", "father", "biological")]),
        _family("f2", [("mother", "common", "biological"), ("father", "common", "biological")]),
    )
    assert traverse(graph, "child", ANCESTORS, BIO) == {"child", "mother", "father", "common"}
    assert traverse(graph, "common", DESCENDANTS, BIO) == {"common", "mother", "father", "child"}


def test_circular_relationship_terminates() -> None:
    graph = _graph(
        _family("f1", [("a", "b", "biological")]),
        _family("f2", [("b", "c", "biological")]),
        _family("f3", [("c", "a", "biological")]),
    )
    assert traverse(graph, "a", ANCESTORS, BIO) == {"a", "b", "c"}
    assert traverse(graph, "a", DESCENDANTS, BIO) == {"a", "b", "c"}


def test_non_biological_links_ignored_unless_enabled() -> None:
    graph = _graph(
        _family("f1", [("child", "bio", "biological"), ("child", "adopter", "adoptive")]),
        _family("f2", [("child", "fosterer", "foster")]),
    )
    assert traverse(graph, "child", ANCESTORS, BIO) == {"child", "bio"}
    assert traverse(graph, "child", ANCESTORS, parentage_types_for(include_adoptive=True)) == {
        "child",
        "bio",
        "adopter",
    }
    assert traverse(graph, "child", ANCESTORS, parentage_types_for(include_foster=True)) == {
        "child",
        "bio",
        "fosterer",
    }
    assert biological_parents(graph, "child") == {"bio"}


def test_none_parent_link_ignored() -> None:
    graph = _graph(_family("f1", [("child", None, "unknown_donor"), ("child", "mum", "biological")]))
    assert traverse(graph, "child", ANCESTORS, BIO) == {"child", "mum"}
    assert biological_parents(graph, "child") == {"mum"}
    assert children(graph, "mum") == {"child"}


def test_biological_parents_are_distinct_across_families() -> None:
    graph = _graph(
        _family("f1", [("child", "mum", "biological")]),
        _family("f2", [("child", "mum", "biological")]),
    )
    assert biological_parents(graph, "child") == {"mum"}


def test_siblings_exclude_self_and_include_half_siblings() -> None:
    graph = _graph(
        _family("f1", [("a", "mum", "biological"), ("b", "mum", "biological")]),
        _family("f2", [("a", "dad", "biological"), ("c", "dad", "biological")]),
    )
    assert siblings(graph, "a") == {"b", "c"}


def test_invalid_direction_raises() -> None:
    import pytest

    with pytest.raises(ValueError):
        traverse(_three_generations(), "child", "sideways", BIO)


def test_partner_edge_is_not_followed() -> None:
    family = Family(
        id="f",
        partners=[FamilyPartner("a", "partner"), FamilyPartner("b", "partner")],
        children=[],
    )
    graph = _graph(family)
    assert traverse(graph, "a", ANCESTORS, BIO) == {"a"}
    assert traverse(graph, "a", DESCENDANTS, BIO) == {"a"}


def test_biological_siblings_require_biological_parent_on_both_sides() -> None:
    graph = _graph(
        _family(
            "f1",
            [
                ("a", "mum", "biological"),
                ("b", "mum", "biological"),  # full/half: shared biological parent
                ("c", "mum", "adoptive"),  # biological for a, adoptive for c
                ("d", "dad", "adoptive"),
                ("a", "dad", "adoptive"),  # shared adoptive parent only
                ("e", "foster", "foster"),
                ("a", "foster", "foster"),
            ],
        ),
        _family("f2", [("a", "dad2", "biological"), ("h", "dad2", "biological")]),
    )
    assert biological_siblings(graph, "a") == {"b", "h"}
    assert siblings(graph, "a") == {"b", "c", "d", "e", "h"}
    assert biological_siblings(graph, "mum") == set()
    assert biological_siblings(graph, "unknown") == set()
