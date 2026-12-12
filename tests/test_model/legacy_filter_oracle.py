"""Frozen copy of the pre-0.4.0 person list filter, used as a regression oracle.

``FilterCriteria`` and ``filter_persons`` below are copied unchanged from
``slaktbusken/ui/person_list_panel.py`` as they were before the extend-filter
feature. The production versions are removed in task 13.5. Tests use this copy
to prove that the new ``FilterModel``/``FilterEvaluator`` keeps the behavior of
the old filter for title, given names, surname, occupation, cluster and the
old year ranges and research fields (Requirements 21.5, 21.6).

Do not change the logic in this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from slaktbusken.model.filtering.research_eval import matches_research
from slaktbusken.model.person import Name
from slaktbusken.services.research_index import ResearchIndex
from slaktbusken.ui.person_list_panel import PersonDisplayInfo


@dataclass
class FilterCriteria:
    """Criteria for filtering the person list (frozen legacy copy)."""

    title: str = ""
    given: str = ""
    surname: str = ""
    event_types: set[str] = field(default_factory=set)
    birth_year_from: str = ""
    birth_year_to: str = ""
    death_year_from: str = ""
    death_year_to: str = ""
    marriage_year_from: str = ""
    marriage_year_to: str = ""
    parish: str = ""
    cluster: str = ""
    occupation: str = ""
    research_existence: str = "all"
    research_status: str = "all"
    research_action: str = "all"


def _year_in_range(year_str: str, from_str: str, to_str: str) -> bool:
    """Check if a year string falls within an optional range (legacy)."""
    from_stripped = from_str.strip()
    to_stripped = to_str.strip()

    if not from_stripped and not to_stripped:
        return True

    if not year_str:
        return False

    try:
        year_int = int(year_str)
    except ValueError:
        return False

    if from_stripped:
        try:
            if year_int < int(from_stripped):
                return False
        except ValueError:
            pass

    if to_stripped:
        try:
            if year_int > int(to_stripped):
                return False
        except ValueError:
            pass

    return True


def person_matches_research_filter(
    person_id: str,
    criteria: FilterCriteria,
    research_index: ResearchIndex | None,
) -> bool:
    """Return True when a person satisfies the three research fields (legacy)."""
    return matches_research(
        person_id,
        criteria.research_existence,
        criteria.research_status,
        criteria.research_action,
        research_index,
    )


def filter_persons(
    persons: list[PersonDisplayInfo],
    criteria: FilterCriteria,
    all_persons_names: dict[str, list[Name]] | None = None,
    research_index: ResearchIndex | None = None,
) -> list[PersonDisplayInfo]:
    """Filter a list of persons by the given criteria using AND logic (legacy)."""
    result: list[PersonDisplayInfo] = []
    title_lower = criteria.title.strip().lower()
    given_lower = criteria.given.strip().lower()
    surname_lower = criteria.surname.strip().lower()
    parish_lower = criteria.parish.strip().lower()
    cluster_lower = criteria.cluster.strip().lower()
    occupation_lower = criteria.occupation.strip().lower()

    for person in persons:
        if title_lower:
            if title_lower not in person.title.lower():
                continue

        if given_lower:
            if all_persons_names and person.person_id in all_persons_names:
                names = all_persons_names[person.person_id]
                if not any(
                    given_lower in name.given.replace("*", "").lower()
                    for name in names
                ):
                    continue
            else:
                if given_lower not in person.given.lower():
                    continue

        if surname_lower:
            if all_persons_names and person.person_id in all_persons_names:
                names = all_persons_names[person.person_id]
                if not any(
                    surname_lower in name.surname.lower()
                    for name in names
                ):
                    continue
            else:
                if surname_lower not in person.surname.lower():
                    continue

        if criteria.event_types:
            if not criteria.event_types.intersection(person.event_types):
                continue

        if not _year_in_range(
            person.birth_year, criteria.birth_year_from, criteria.birth_year_to
        ):
            continue

        if not _year_in_range(
            person.death_year, criteria.death_year_from, criteria.death_year_to
        ):
            continue

        if not _year_in_range(
            person.marriage_year, criteria.marriage_year_from, criteria.marriage_year_to
        ):
            continue

        if parish_lower:
            if parish_lower not in person.parish_names:
                continue

        if cluster_lower:
            if not any(cluster_lower in cn for cn in person.cluster_names):
                continue

        if occupation_lower:
            if occupation_lower not in person.occupation.lower():
                continue

        if not person_matches_research_filter(
            person.person_id, criteria, research_index
        ):
            continue

        result.append(person)

    return result
