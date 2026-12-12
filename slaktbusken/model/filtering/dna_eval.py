"""DNA and Clusters tab evaluation of the extended person filter.

Pure logic (no Qt). Evaluates DNA profile existence, the DNA_Match_Filter and
the Cluster_Filter over the persons of an ``EvaluationContext`` and returns
the matching subset of a candidate set. All active conditions are combined
with AND.
"""

from __future__ import annotations

from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import (
    NEUTRAL_OPTION,
    DnaClusterSettings,
)

_HAS = "has"
_MISSING = "missing"


def _cluster_person_ids(ctx: EvaluationContext, needle: str) -> set[str]:
    """Persons in any cluster whose name contains ``needle`` (case-insensitive).

    Same semantics as the previous filter: case-insensitive substring over the
    names of the clusters the person belongs to.
    """
    result: set[str] = set()
    for cluster in ctx.data.dna_clusters:
        if needle in (cluster.name or "").lower():
            result.update(cluster.person_ids)
    return result


def filter_dna_clusters(
    ctx: EvaluationContext, settings: DnaClusterSettings, candidates: set[str]
) -> set[str]:
    """Return the subset of ``candidates`` that satisfies the DNA and Clusters tab.

    Neutral settings return ``candidates`` unchanged.
    """
    existence = settings.profile_existence
    match_person = settings.dna_match_person_id
    needle = (settings.cluster_name or "").strip().lower()

    result = set(candidates)

    if existence in (_HAS, _MISSING) and existence != NEUTRAL_OPTION:
        with_profile = {
            person_id for person_id in result if ctx.dna_profile_ids(person_id)
        }
        result = with_profile if existence == _HAS else result - with_profile

    if match_person is not None:
        if match_person not in ctx.known_person_ids or not ctx.dna_profile_ids(
            match_person
        ):
            return set()
        result &= ctx.dna_match_persons(match_person)

    if needle:
        result &= _cluster_person_ids(ctx, needle)

    return result
