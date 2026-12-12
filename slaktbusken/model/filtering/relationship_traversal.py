"""Relationship traversal and one-hop relationship lookups for the filter.

Pure logic over ``RelationshipGraph`` (no Qt). Traversal is start-inclusive,
follows only the allowed parentage types and terminates on cycles and
pedigree collapse.
"""

from __future__ import annotations

from collections import deque

from slaktbusken.relationship.graph_builder import RelationshipGraph

ANCESTORS = "ancestors"
DESCENDANTS = "descendants"

BIOLOGICAL = "biological"
ADOPTIVE = "adoptive"
FOSTER = "foster"


def parentage_types_for(
    include_adoptive: bool = False, include_foster: bool = False
) -> frozenset[str]:
    """Return the parentage types to follow: biological plus optional extras."""
    types = {BIOLOGICAL}
    if include_adoptive:
        types.add(ADOPTIVE)
    if include_foster:
        types.add(FOSTER)
    return frozenset(types)


def traverse(
    graph: RelationshipGraph,
    start: str,
    direction: str,
    parentage_types: frozenset[str],
) -> set[str]:
    """Breadth-first traversal from ``start``, including ``start`` itself.

    Args:
        graph: Relationship graph from ``build_relationship_graph``.
        start: Person id to start from.
        direction: ``"ancestors"`` (follow ``child`` edges, upward) or
            ``"descendants"`` (follow ``parent`` edges, downward).
        parentage_types: Parentage types whose edges may be followed.

    Returns:
        Set of reached person ids, each once, including ``start``.
    """
    if direction == ANCESTORS:
        edge_type = "child"
    elif direction == DESCENDANTS:
        edge_type = "parent"
    else:
        raise ValueError(f"Unknown direction: {direction!r}")

    visited: set[str] = {start}
    queue: deque[str] = deque([start])
    while queue:
        current = queue.popleft()
        for edge in graph.get_edges(current):
            if edge.edge_type != edge_type:
                continue
            if edge.parentage_type not in parentage_types:
                continue
            if edge.target in visited:
                continue
            visited.add(edge.target)
            queue.append(edge.target)
    return visited


def biological_parents(graph: RelationshipGraph, person_id: str) -> set[str]:
    """Distinct biological parents of a person (links without parent excluded)."""
    return {
        edge.target
        for edge in graph.get_edges(person_id)
        if edge.edge_type == "child" and edge.parentage_type == BIOLOGICAL
    }


def children(graph: RelationshipGraph, person_id: str) -> set[str]:
    """Distinct children of a person, any parentage type."""
    return {
        edge.target
        for edge in graph.get_edges(person_id)
        if edge.edge_type == "parent"
    }


def partners(graph: RelationshipGraph, person_id: str) -> set[str]:
    """Distinct partners sharing a family with the person."""
    return {
        edge.target
        for edge in graph.get_edges(person_id)
        if edge.edge_type == "partner" and edge.target != person_id
    }


def siblings(graph: RelationshipGraph, person_id: str) -> set[str]:
    """Persons sharing at least one parent (any parentage type), excluding self."""
    result: set[str] = set()
    for edge in graph.get_edges(person_id):
        if edge.edge_type != "child":
            continue
        for sibling_edge in graph.get_edges(edge.target):
            if sibling_edge.edge_type == "parent":
                result.add(sibling_edge.target)
    result.discard(person_id)
    return result


def biological_siblings(graph: RelationshipGraph, person_id: str) -> set[str]:
    """Persons sharing a parent that is biological for both, excluding self."""
    result: set[str] = set()
    parent_ids = {
        edge.target
        for edge in graph.get_edges(person_id)
        if edge.edge_type == "child" and edge.parentage_type == BIOLOGICAL
    }
    for parent_id in parent_ids:
        for edge in graph.get_edges(parent_id):
            if edge.edge_type == "parent" and edge.parentage_type == BIOLOGICAL:
                result.add(edge.target)
    result.discard(person_id)
    return result
