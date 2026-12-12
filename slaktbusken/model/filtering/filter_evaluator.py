"""Single entry point that evaluates a FilterModel against a project.

Qt-free and read only. A fresh EvaluationContext is built per call.
"""

from __future__ import annotations

from slaktbusken.model.filtering.dna_eval import filter_dna_clusters
from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.events_eval import filter_events_places
from slaktbusken.model.filtering.filter_model import (
    TAB_DNA_CLUSTERS,
    TAB_EVENTS_PLACES,
    TAB_GENERAL,
    TAB_RELATIONSHIPS,
    TAB_RESEARCH,
    FilterModel,
)
from slaktbusken.model.filtering.general_eval import filter_general
from slaktbusken.model.filtering.relationships_eval import filter_relationships
from slaktbusken.model.filtering.research_eval import filter_research
from slaktbusken.model.project import ProjectData


class FilterEvaluator:
    """Evaluates all tabs of a FilterModel."""

    @staticmethod
    def evaluate(data: ProjectData, model: FilterModel) -> set[str]:
        """Ids of the persons that satisfy every active condition.

        Starts from all persons of the project and intersects the result of
        each tab with active conditions (General, Events and Places,
        Relationships, DNA and Clusters, Research Cases). Stops once the
        running set is empty.
        """
        ctx = EvaluationContext(data)
        result: set[str] = set(ctx.known_person_ids)
        steps = (
            (TAB_GENERAL, filter_general, model.general),
            (TAB_EVENTS_PLACES, filter_events_places, model.events_places),
            (TAB_RELATIONSHIPS, filter_relationships, model.relationships),
            (TAB_DNA_CLUSTERS, filter_dna_clusters, model.dna_clusters),
            (TAB_RESEARCH, filter_research, model.research),
        )
        for tab, evaluate_tab, settings in steps:
            if not result:
                break
            if model.tab_count(tab) == 0:
                continue
            result &= evaluate_tab(ctx, settings, result)  # type: ignore[operator]
        return result
