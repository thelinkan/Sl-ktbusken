"""Unit tests for LineageColorService."""

from __future__ import annotations

from slaktbusken.model.family import Family, FamilyPartner, ParentChildLink
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.services.lineage_color_service import LineageColorService


class _Tree:
    """Small builder for test family trees."""

    def __init__(self) -> None:
        self.persons: dict[str, Person] = {}
        self.families: list[Family] = []

    def person(self, pid: str, sex: str) -> str:
        if pid not in self.persons:
            self.persons[pid] = Person(
                id=pid, sex=sex, names=[Name(type="birth", given=pid, surname="X")]
            )
        return pid

    def family(
        self,
        father: str | None,
        mother: str | None,
        children: list[str],
        parentage: str = "biological",
    ) -> Family:
        partners = []
        parents = []
        if father:
            self.person(father, "M")
            partners.append(FamilyPartner(person_id=father, role="father"))
            parents.append(father)
        if mother:
            self.person(mother, "F")
            partners.append(FamilyPartner(person_id=mother, role="mother"))
            parents.append(mother)
        links = []
        for child in children:
            self.person(child, "U")
            for parent in parents:
                links.append(
                    ParentChildLink(child_id=child, parent_id=parent, parentage_type=parentage)
                )
        fam = Family(
            id=f"fam{len(self.families)}",
            partners=partners,
            children=list(children),
            parent_child_links=links,
        )
        self.families.append(fam)
        return fam

    def data(self) -> ProjectData:
        return ProjectData(
            persons=list(self.persons.values()),
            families=self.families,
            project=ProjectMetadata(title="Test"),
        )

    def compute(self, main: str | None = "me") -> dict:
        return LineageColorService(self.data()).compute(main)


def _base_tree() -> _Tree:
    """me <- f,m ; f <- ff,fm ; m <- mf,mm ; ff <- fff,ffm ; fff <- ffff,ffff_m."""
    t = _Tree()
    t.family("f", "m", ["me"])
    t.family("ff", "fm", ["f"])
    t.family("mf", "mm", ["m"])
    t.family("fff", "ffm", ["ff"])
    t.family("ffff", "fffm", ["fff"])
    t.family("fffff", "ffffm", ["ffff"])
    return t


class TestAncestors:
    def test_parents_grandparents_and_great_grandparents(self) -> None:
        r = _base_tree().compute()
        assert r["f"] == (("F",),)
        assert r["m"] == (("M",),)
        assert r["ff"] == (("F", "F"),)
        assert r["fm"] == (("F", "M"),)
        assert r["mf"] == (("M", "F"),)
        assert r["mm"] == (("M", "M"),)
        assert r["fff"] == (("F", "F", "F"),)
        assert r["ffm"] == (("F", "F", "M"),)

    def test_older_ancestors_share_generation_three_line(self) -> None:
        r = _base_tree().compute()
        assert r["ffff"] == (("F", "F", "F"),)
        assert r["fffff"] == (("F", "F", "F"),)
        assert r["fffm"] == (("F", "F", "F"),)

    def test_main_person_has_no_entry(self) -> None:
        assert "me" not in _base_tree().compute()

    def test_parent_slot_follows_sex_not_link_order(self) -> None:
        t = _Tree()
        t.person("mom", "F")
        t.person("dad", "M")
        t.family("dad", "mom", ["me"])
        # Reverse the link order and partner order.
        fam = t.families[0]
        fam.partners.reverse()
        fam.parent_child_links.reverse()
        r = t.compute()
        assert r["dad"] == (("F",),)
        assert r["mom"] == (("M",),)


class TestRelatives:
    def test_sibling_of_ancestor_and_cousin_get_ancestor_line(self) -> None:
        t = _base_tree()
        t.family("fff", "ffm", ["uncle"])  # sibling of ff
        t.family("uncle", "uncle_wife", ["cousin"])
        r = t.compute()
        # The uncle is a sibling of ff (line F,F), so he shares ff's line.
        assert r["uncle"] == (("F", "F"),)
        assert r["cousin"] == (("F", "F"),)

    def test_half_sibling_of_ancestor_shares_ancestor_line(self) -> None:
        t = _base_tree()
        t.family("fff", "other_wife", ["half_uncle"])
        assert t.compute()["half_uncle"] == (("F", "F"),)

    def test_child_of_oldest_ancestor_keeps_capped_line(self) -> None:
        t = _base_tree()
        t.family("fffff", "other_wife", ["old_sibling"])
        assert t.compute()["old_sibling"] == (("F", "F", "F"),)

    def test_spouse_of_blood_relative_has_no_line(self) -> None:
        t = _base_tree()
        t.family("fff", "ffm", ["uncle"])
        t.family("uncle", "uncle_wife", ["cousin"])
        assert "uncle_wife" not in t.compute()

    def test_sixth_cousin_far_down_a_line(self) -> None:
        t = _base_tree()
        previous = "fffff"
        for i in range(1, 8):
            child = f"d{i}"
            t.family(previous, f"w{i}", [child])
            previous = child
        r = t.compute()
        assert r["d7"] == (("F", "F", "F"),)
        assert "w7" not in r

    def test_sibling_has_both_parent_lines_father_first(self) -> None:
        t = _base_tree()
        t.family("f", "m", ["sister"])
        assert t.compute()["sister"] == (("F",), ("M",))

    def test_half_sibling_gets_only_the_shared_parent_line(self) -> None:
        t = _base_tree()
        t.family("f", "stepmom", ["half"])
        assert t.compute()["half"] == (("F",),)

    def test_cousin_marriage_child_is_split_father_first(self) -> None:
        t = _base_tree()
        t.family("f", "m", ["sister"])
        t.family("ff", "fm", ["aunt"])
        t.family("mf", "mm", ["uncle_m"])
        t.family("aunt", "x", ["c1"])
        t.family("y", "uncle_m", ["c2"])
        t.family("c1", "c2", ["child"])
        r = t.compute()
        # aunt is a sibling of f, uncle_m a sibling of m.
        assert r["aunt"] == (("F",),)
        assert r["uncle_m"] == (("M",),)
        assert r["c1"] == (("F",),)
        assert r["c2"] == (("M",),)
        assert r["child"] == (("F",), ("M",))

    def test_descendants_of_main_person_have_no_line(self) -> None:
        t = _base_tree()
        t.family("me", "wife", ["kid"])
        r = t.compute()
        assert "kid" not in r
        assert "wife" not in r

    def test_non_biological_links_are_ignored(self) -> None:
        t = _base_tree()
        t.family("f", "m", ["foster_kid"], parentage="foster")
        r = t.compute()
        assert "foster_kid" not in r

    def test_family_without_links_falls_back_to_partners(self) -> None:
        t = _Tree()
        t.person("me", "U")
        t.person("f", "M")
        t.person("m", "F")
        t.families.append(
            Family(
                id="fam0",
                partners=[
                    FamilyPartner(person_id="f", role="father"),
                    FamilyPartner(person_id="m", role="mother"),
                ],
                children=["me"],
            )
        )
        r = t.compute()
        assert r["f"] == (("F",),)
        assert r["m"] == (("M",),)


class TestRobustness:
    def test_no_main_person_returns_empty(self) -> None:
        assert _base_tree().compute(None) == {}

    def test_unknown_main_person_returns_empty(self) -> None:
        assert _base_tree().compute("nobody") == {}

    def test_main_person_without_parents_returns_empty(self) -> None:
        t = _Tree()
        t.person("me", "M")
        assert t.compute() == {}

    def test_cycle_terminates(self) -> None:
        t = _Tree()
        t.family("f", "m", ["me"])
        t.family("me", None, ["f"])  # me is also the parent of its own father
        r = t.compute()
        assert "me" not in r
        assert r["f"] == (("F",),)

    def test_pedigree_collapse_nearest_generation_wins(self) -> None:
        t = _Tree()
        t.family("f", "m", ["me"])
        t.family("shared", "fm", ["f"])
        t.family("shared", "mm", ["m"])
        r = t.compute()
        assert r["shared"] == (("F", "F"),)
