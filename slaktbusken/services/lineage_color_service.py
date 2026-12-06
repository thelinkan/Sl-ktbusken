"""Släktlinjer för färgade kantlinjer i diagrammet.

LineageColorService bestämmer för varje blodsförvant till huvudpersonen vilken
eller vilka av huvudpersonens släktlinjer personen tillhör. En släktlinje är en
tuppel av ``"F"`` (far) och ``"M"`` (mor), räknat uppåt från huvudpersonen:
``("F",)`` är fadern och ``("F", "M")`` är faderns mor.

Regler:

* Huvudpersonens förfäder får egen linje upp till ``MAX_GENERATIONS``
  generationer. Äldre förfäder får linjen för sin förfader i sista generationen.
* Alla biologiska ättlingar till en färgad förfader (kusiner, syssling osv.
  utan djupbegränsning) får förälderns linje.
* Syskon till en förfader får förfaderns linje. Ett barn till en förfader i
  generation 2-3 är syskon till förfaderns generation närmare huvudpersonen
  och får därför den förfaderns linje.
* Barn till två färgade föräldrar får båda föräldrarnas linjer, faderns först,
  högst två. Make/maka och svärfamilj saknar linje om de inte själva är
  blodsförvanter, men deras barn med en blodsförvant färgas via blodsföräldern.
* Endast biologiska föräldrabarnband följs.
* Huvudpersonen och dennes egna ättlingar får ingen linje.
"""

from __future__ import annotations

import logging
from collections import deque
from typing import Optional

from slaktbusken.model.project import ProjectData

logger = logging.getLogger(__name__)

#: En släktlinje: tuppel av "F"/"M" från huvudpersonen och uppåt.
LineId = tuple[str, ...]

#: Antal förfädersgenerationer som får egen linje.
MAX_GENERATIONS = 3

#: Högsta antal linjer per person (hel färg eller delad kant).
MAX_LINES_PER_PERSON = 2

_BIOLOGICAL = "biological"
_MALE_SEX = frozenset({"M", "male"})
_FEMALE_SEX = frozenset({"F", "female"})

# Skydd mot cirkelreferenser: hur många gånger en persons linjer får uppdateras.
_MAX_UPDATES_PER_PERSON = 6


class LineageColorService:
    """Computes which ancestor lines each blood relative belongs to."""

    def __init__(self, project_data: ProjectData) -> None:
        """Initialize with project data containing persons and families.

        Args:
            project_data: The root project data container.
        """
        self._data = project_data

    def compute(self, main_person_id: Optional[str]) -> dict[str, tuple[LineId, ...]]:
        """Return the lineage ids of every blood relative of the main person.

        Args:
            main_person_id: The main person, or ``None`` if none is set.

        Returns:
            Mapping from person id to one or two line ids (father side first).
            The main person and non-blood relatives have no entry. Empty if
            the main person is unset or unknown.
        """
        if not main_person_id:
            return {}

        sex_of = {p.id: (p.sex or "").strip() for p in self._data.persons}
        if main_person_id not in sex_of:
            return {}

        parents_of = self._build_parent_index(sex_of)
        children_of: dict[str, list[str]] = {}
        for child_id, (father, mother) in parents_of.items():
            for parent_id in (father, mother):
                if parent_id is not None:
                    children_of.setdefault(parent_id, []).append(child_id)

        result: dict[str, tuple[LineId, ...]] = {}
        ancestors, generations = self._assign_ancestor_lines(
            main_person_id, parents_of
        )
        for pid, line in ancestors.items():
            result[pid] = (line,)

        self._spread_to_descendants(
            main_person_id, generations, result, parents_of, children_of
        )
        result.pop(main_person_id, None)
        return result

    # ------------------------------------------------------------------
    # Index
    # ------------------------------------------------------------------

    def _build_parent_index(
        self, sex_of: dict[str, str]
    ) -> dict[str, tuple[Optional[str], Optional[str]]]:
        """Map each child to its biological (father, mother), by sex.

        A child with parent-child links uses only its biological links. A child
        without any link in a family falls back to that family's partners,
        like :class:`LineageComputer`.
        """
        collected: dict[str, list[str]] = {}
        for family in self._data.families:
            links_by_child: dict[str, list] = {}
            for link in family.parent_child_links:
                links_by_child.setdefault(link.child_id, []).append(link)
            for child_id in family.children:
                links = links_by_child.get(child_id)
                if links:
                    candidates = [
                        link.parent_id
                        for link in links
                        if link.parent_id and link.parentage_type == _BIOLOGICAL
                    ]
                else:
                    candidates = [p.person_id for p in family.partners]
                bucket = collected.setdefault(child_id, [])
                for parent_id in candidates:
                    if parent_id != child_id and parent_id not in bucket:
                        bucket.append(parent_id)

        return {
            child_id: _split_by_sex(parent_ids[:2], sex_of)
            for child_id, parent_ids in collected.items()
            if parent_ids
        }

    # ------------------------------------------------------------------
    # Ancestors
    # ------------------------------------------------------------------

    def _assign_ancestor_lines(
        self,
        main_person_id: str,
        parents_of: dict[str, tuple[Optional[str], Optional[str]]],
    ) -> tuple[dict[str, LineId], dict[str, int]]:
        """Give each ancestor its line; nearest generation wins on collapse.

        Returns:
            ``(lines, generations)``. ``generations`` holds each ancestor's real
            generation (1 = parents), which is not capped like the line is.
        """
        lines: dict[str, LineId] = {}
        generations: dict[str, int] = {}
        queue: deque[tuple[str, LineId, int]] = deque([(main_person_id, (), 0)])
        seen = {main_person_id}
        while queue:
            person_id, line, generation = queue.popleft()
            father, mother = parents_of.get(person_id, (None, None))
            for side, parent_id in (("F", father), ("M", mother)):
                if parent_id is None:
                    continue
                if parent_id in seen:
                    if parent_id != main_person_id:
                        continue
                    logger.warning(
                        "Cycle detected in lineage colors: main person '%s' "
                        "is its own ancestor",
                        main_person_id,
                    )
                    continue
                parent_line = line + (side,) if len(line) < MAX_GENERATIONS else line
                seen.add(parent_id)
                lines[parent_id] = parent_line
                generations[parent_id] = generation + 1
                queue.append((parent_id, parent_line, generation + 1))
        return lines, generations

    # ------------------------------------------------------------------
    # Descendants
    # ------------------------------------------------------------------

    def _spread_to_descendants(
        self,
        main_person_id: str,
        generations: dict[str, int],
        result: dict[str, tuple[LineId, ...]],
        parents_of: dict[str, tuple[Optional[str], Optional[str]]],
        children_of: dict[str, list[str]],
    ) -> None:
        """Spread lines from the colored ancestors to all their descendants.

        A child of a direct ancestor from generation 2 to ``MAX_GENERATIONS``
        is a sibling of an ancestor one generation closer, so it takes that
        ancestor's line (the parent's line without its last step). Otherwise a
        child takes its parents' lines as they are.
        """
        queue: deque[str] = deque(sorted(generations))
        updates: dict[str, int] = {}
        while queue:
            current = queue.popleft()
            for child_id in children_of.get(current, ()):
                if child_id == main_person_id or child_id in generations:
                    continue
                father, mother = parents_of[child_id]
                merged: list[LineId] = []
                for parent_id in (father, mother):
                    if parent_id is None:
                        continue
                    for line in self._lines_passed_down(
                        parent_id, generations, result
                    ):
                        if line not in merged:
                            merged.append(line)
                new_value = tuple(merged[:MAX_LINES_PER_PERSON])
                if not new_value or result.get(child_id) == new_value:
                    continue
                count = updates.get(child_id, 0)
                if count >= _MAX_UPDATES_PER_PERSON:
                    logger.warning(
                        "Lineage colors did not settle for person '%s'", child_id
                    )
                    continue
                updates[child_id] = count + 1
                result[child_id] = new_value
                queue.append(child_id)


    @staticmethod
    def _lines_passed_down(
        parent_id: str,
        generations: dict[str, int],
        result: dict[str, tuple[LineId, ...]],
    ) -> tuple[LineId, ...]:
        """Return the lines a parent gives to a child who is not an ancestor."""
        lines = result.get(parent_id, ())
        generation = generations.get(parent_id)
        if generation is not None and 2 <= generation <= MAX_GENERATIONS:
            return (lines[0][:-1],)
        return lines


def _split_by_sex(
    parent_ids: list[str], sex_of: dict[str, str]
) -> tuple[Optional[str], Optional[str]]:
    """Place up to two parents into (father, mother) by sex.

    Ambiguous cases (equal or unknown sexes) keep the link order. A lone parent
    goes to the mother slot if female and otherwise to the father slot.
    """
    if not parent_ids:
        return None, None
    if len(parent_ids) == 1:
        only = parent_ids[0]
        if sex_of.get(only, "") in _FEMALE_SEX:
            return None, only
        return only, None
    first, second = parent_ids[0], parent_ids[1]
    first_sex = sex_of.get(first, "")
    second_sex = sex_of.get(second, "")
    swap = (first_sex in _FEMALE_SEX and second_sex not in _FEMALE_SEX) or (
        second_sex in _MALE_SEX and first_sex not in _MALE_SEX
    )
    return (second, first) if swap else (first, second)
