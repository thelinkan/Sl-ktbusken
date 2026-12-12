"""Research Cases tab evaluation of the extended person filter.

Pure logic (no Qt). The per-person decision is ``matches_research``.
"""

from __future__ import annotations

from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import NEUTRAL_OPTION, ResearchSettings
from slaktbusken.model.research_case import is_pending
from slaktbusken.services.research_index import ResearchIndex


def matches_research(
    person_id: str,
    existence: str,
    status: str,
    action: str,
    research_index: ResearchIndex | None,
) -> bool:
    """Return True when a person satisfies the three research filter fields.

    Only cases linked directly to the person count. Within one case the status
    and action conditions must both hold (one and the same case satisfies
    both); the person matches when at least one linked case does.

    ``existence == "none"`` matches only persons with no linked case, and the
    status and action fields are then ignored. Without an index every person
    has no cases.
    """
    cases = (
        research_index.cases_for_entity("person", person_id)
        if research_index is not None
        else []
    )

    if existence == "none":
        return not cases

    if existence == "all" and status == "all" and action == "all":
        return True

    # "Enbart avslutade ärenden": every case of the person must be closed.
    if status == "closed_only" and any(case.status != "closed" for case in cases):
        return False

    def case_matches(case) -> bool:  # noqa: ANN001 - ResearchCase
        if status == "open" and case.status == "closed":
            return False
        if status == "closed_only" and case.status != "closed":
            return False
        if action != "all":
            actions = research_index.actions_for_case(case.id)
            if action == "pending" and not any(is_pending(a) for a in actions):
                return False
            if action == "completed" and not any(not is_pending(a) for a in actions):
                return False
            if action == "none" and actions:
                return False
        return True

    return any(case_matches(case) for case in cases)


def filter_research(
    ctx: EvaluationContext, settings: ResearchSettings, candidates: set[str]
) -> set[str]:
    """Return the subset of ``candidates`` that satisfies the Research tab.

    Neutral settings return ``candidates`` unchanged.
    """
    if (
        settings.cases == NEUTRAL_OPTION
        and settings.status == NEUTRAL_OPTION
        and settings.actions == NEUTRAL_OPTION
    ):
        return set(candidates)

    index = ctx.research_index()
    return {
        person_id
        for person_id in candidates
        if matches_research(
            person_id, settings.cases, settings.status, settings.actions, index
        )
    }
