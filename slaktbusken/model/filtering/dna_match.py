"""Pure DNA-match person resolution for the DNA_Match_Filter.

No Qt dependencies.
"""

from __future__ import annotations

from slaktbusken.model.dna import DnaMatch, DnaProfile


def dna_match_person_ids(
    person_id: str,
    profiles: list[DnaProfile],
    matches: list[DnaMatch],
) -> set[str]:
    """Return the selected person plus every person sharing a DnaMatch with
    any of their profiles, in either profile1_id/profile2_id position.

    The selected person is always included, even without profiles or matches
    (and even if the id does not exist in the project).
    """
    own_profile_ids = {p.id for p in profiles if p.person_id == person_id}
    result: set[str] = {person_id}
    if not own_profile_ids:
        return result

    other_profile_ids: set[str] = set()
    for m in matches:
        if m.profile1_id in own_profile_ids:
            other_profile_ids.add(m.profile2_id)
        if m.profile2_id in own_profile_ids:
            other_profile_ids.add(m.profile1_id)

    result.update(p.person_id for p in profiles if p.id in other_profile_ids)
    return result
