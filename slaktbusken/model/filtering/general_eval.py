"""General tab evaluation of the extended person filter.

Pure logic (no Qt). Evaluates names, gender, title, occupation and notes over
the persons of an ``EvaluationContext`` and returns the matching subset of a
candidate set. All active conditions are combined with AND.
"""

from __future__ import annotations

from slaktbusken.model.filtering.evaluator import EvaluationContext
from slaktbusken.model.filtering.filter_model import GENDER_ALL, GeneralSettings
from slaktbusken.model.person import Person

_KNOWN_SEX = frozenset({"M", "F", "X", "U"})
_BIRTH_TYPE = "birth"


def _needle(text: str) -> str:
    """Trimmed, lower-cased search text; empty means no restriction."""
    return text.strip().lower()


def _person_matches(
    person: Person,
    given: str,
    surname: str,
    birth_surname: str,
    gender: str,
    title: str,
    occupation: str,
    notes: str,
) -> bool:
    if gender != GENDER_ALL:
        sex = person.sex if person.sex in _KNOWN_SEX else "U"
        if sex != gender:
            return False
    # Given names and Surname are evaluated independently, so different Name
    # records may satisfy each condition.
    if given and not any(
        given in (n.given or "").replace("*", "").lower() for n in person.names
    ):
        return False
    if surname and not any(surname in (n.surname or "").lower() for n in person.names):
        return False
    if birth_surname and not any(
        n.type == _BIRTH_TYPE and birth_surname in (n.surname or "").lower()
        for n in person.names
    ):
        return False
    if title and title not in (person.title or "").lower():
        return False
    if occupation and occupation not in (person.occupation or "").lower():
        return False
    if notes and notes not in (person.notes or "").lower():
        return False
    return True


def filter_general(
    ctx: EvaluationContext, settings: GeneralSettings, candidates: set[str]
) -> set[str]:
    """Return the subset of ``candidates`` that satisfies the General tab.

    Neutral settings return ``candidates`` unchanged. Ids that do not resolve
    to a person are excluded when any condition is active.
    """
    given = _needle(settings.given).replace("*", "")
    surname = _needle(settings.surname)
    birth_surname = _needle(settings.birth_surname)
    gender = settings.gender
    title = _needle(settings.title)
    occupation = _needle(settings.occupation)
    notes = _needle(settings.notes)

    if not (
        given
        or surname
        or birth_surname
        or title
        or occupation
        or notes
        or gender != GENDER_ALL
    ):
        return set(candidates)

    persons = {p.id: p for p in ctx.data.persons}
    result: set[str] = set()
    for person_id in candidates:
        person = persons.get(person_id)
        if person is not None and _person_matches(
            person, given, surname, birth_surname, gender, title, occupation, notes
        ):
            result.add(person_id)
    return result
