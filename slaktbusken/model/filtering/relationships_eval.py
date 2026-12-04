"""Relationships tab evaluation of the extended person filter.

Pure logic (no Qt). Evaluates biological parents, children, partners,
siblings, Ancestor_Filter and Descendant_Filter over a candidate set. All
active conditions are combined with AND.
"""

from __future__ import annotations

from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import (
    NEUTRAL_OPTION,
    PersonRelationFilter,
    RelationshipSettings,
)
from slaktbusken.model.filtering.relationship_traversal import parentage_types_for

_HAS = "has"
_MISSING = "missing"


def _parents_match(option: str, count: int) -> bool:
    if option == "has_both":
        return count >= 2
    if option == "missing_exactly_one":
        return count == 1
    if option == "missing_at_least_one":
        return count < 2
    if option == "missing_both":
        return count == 0
    return True


def _has_missing_match(option: str, count: int) -> bool:
    if option == _HAS:
        return count > 0
    if option == _MISSING:
        return count == 0
    return True


def _siblings_match(ctx: EvaluationContext, option: str, person_id: str) -> bool:
    if option == "has_biological":
        return len(ctx.biological_siblings(person_id)) > 0
    return _has_missing_match(option, len(ctx.siblings(person_id)))


def _relation_ids(
    ctx: EvaluationContext, relation: PersonRelationFilter, ancestors: bool
) -> set[str]:
    """Start-inclusive ids reachable from the selected person (empty if unknown)."""
    person_id = relation.person_id
    if person_id is None:
        return set()
    types = parentage_types_for(relation.include_adoptive, relation.include_foster)
    if ancestors:
        return ctx.ancestors(person_id, types)
    return ctx.descendants(person_id, types)


def filter_relationships(
    ctx: EvaluationContext, settings: RelationshipSettings, candidates: set[str]
) -> set[str]:
    """Return the subset of ``candidates`` that satisfies the Relationships tab.

    Neutral settings return ``candidates`` unchanged.
    """
    result = set(candidates)

    if settings.ancestor_filter.is_active():
        result &= _relation_ids(ctx, settings.ancestor_filter, True)
    if settings.descendant_filter.is_active():
        result &= _relation_ids(ctx, settings.descendant_filter, False)

    checks = (
        (settings.biological_parents, ctx.biological_parents, _parents_match),
        (settings.children, ctx.children, _has_missing_match),
        (settings.partners, ctx.partners, _has_missing_match),
    )
    for option, lookup, matcher in checks:
        if option == NEUTRAL_OPTION:
            continue
        result = {pid for pid in result if matcher(option, len(lookup(pid)))}
    if settings.siblings != NEUTRAL_OPTION:
        option = settings.siblings
        result = {pid for pid in result if _siblings_match(ctx, option, pid)}
    return result
