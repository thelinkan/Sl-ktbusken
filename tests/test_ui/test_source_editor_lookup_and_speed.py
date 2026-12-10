"""The source editor: fast list, finding a source again, and media from a Boende.

Three problems, three groups of tests:

* The source list read every event once per source, so opening it and filtering
  took minutes in a large project.
* "Sök" in the event and residence editors compared the pasted reference with
  the saved one, which the source editor has rewritten (the ``(AID: ..., NAD:
  ...)`` part is dropped), so an existing source was never found and a new copy
  was offered.
* The source editor opened from a Boende got no project folder, so it could
  neither show nor add media.
"""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QApplication

from slaktbusken.model.event import DateValue, Event, Participant, PlaceRef, SourceRef
from slaktbusken.model.person import Name, Person
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.model.residence import Endpoint, Observation, ResidenceFact
from slaktbusken.model.source import ArkivReferens, Source
from slaktbusken.parsing.reference_parser import parse_reference
from slaktbusken.services.source_lookup import (
    filter_sources,
    find_source_for_reference,
    find_sources_for_reference,
)
from slaktbusken.services.source_stats import (
    UsageStats,
    compute_usage_stats,
    compute_usage_stats_by_source,
)
from tests.benchmarks.synthetic_project import generate_project

#: A reference as Arkiv Digital gives it.
PASTED = (
    "Ljusdal (X) AI:20b (1871-1875) Bild 163 / sid 379 "
    "(AID: v135959.b163.s379, NAD: SE/HLA/1010113)"
)
#: The same volume, another page: it shares the NAD but is another source.
OTHER_PAGE = (
    "Ljusdal (X) AI:20b (1871-1875) Bild 164 / sid 380 "
    "(AID: v135959.b164.s380, NAD: SE/HLA/1010113)"
)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def _ref(source_id: str) -> SourceRef:
    return SourceRef(source_id=source_id, quality="high")


def _saved_source(source_id: str, pasted: str = PASTED) -> Source:
    """The Source the editor saves when *pasted* is pasted into it."""
    parsed = parse_reference(pasted)
    assert parsed is not None
    return Source(
        id=source_id,
        provider="Arkiv Digital",
        source_type="church_book",
        title=parsed.title,
        reference_text=parsed.reference_text,
        arkivreferens=parsed.arkivreferens,
        arkivreferenser=list(parsed.arkivreferenser),
    )


# ---------------------------------------------------------------------------
# Finding an existing source
# ---------------------------------------------------------------------------


class TestFindExistingSource:
    def test_the_saved_text_is_not_the_pasted_text(self) -> None:
        # The reason the old comparison never matched.
        source = _saved_source("s1")
        assert source.reference_text.lower() != PASTED.lower()
        assert "AID" not in source.reference_text

    def test_pasted_reference_finds_the_saved_source(self) -> None:
        source = _saved_source("s1")
        assert find_source_for_reference([source], PASTED) is source

    def test_arkivdigital_prefix_is_ignored(self) -> None:
        source = _saved_source("s1")
        assert find_source_for_reference([source], "ArkivDigital: " + PASTED) is source

    def test_saved_form_of_the_reference_finds_it_too(self) -> None:
        source = _saved_source("s1")
        text = "Ljusdal (X) AI:20b (1871-1875) Bild: 163 Sida: 379"
        assert find_source_for_reference([source], text) is source

    def test_case_and_spacing_do_not_matter(self) -> None:
        source = _saved_source("s1")
        spaced = "  " + PASTED.replace(" ", "  ") + "\n"
        assert find_source_for_reference([source], spaced) is source
        shouting = "LJUSDAL (X) AI:20B (1871-1875) BILD: 163 SIDA: 379"
        assert find_source_for_reference([source], shouting) is source

    def test_same_aid_finds_a_source_saved_with_other_text(self) -> None:
        # An older or imported source: different reference text, same AID.
        source = Source(
            id="old", provider="Arkiv Digital", source_type="church_book",
            title="Ljusdal AI:20b", reference_text="Husförhörslängd Ljusdal 1871",
            arkivreferenser=[ArkivReferens("Arkiv Digital", "v135959.b163.s379")],
        )
        assert find_source_for_reference([source], PASTED) is source

    def test_another_page_of_the_same_volume_is_not_the_same_source(self) -> None:
        other = _saved_source("other", OTHER_PAGE)
        # Same NAD, different AID and page: pasting page 163 must not pick it.
        assert find_sources_for_reference([other], PASTED) == []
        assert find_source_for_reference([other], PASTED) is None

    def test_the_right_page_wins_among_many(self) -> None:
        wanted = _saved_source("wanted")
        sources = [_saved_source("other", OTHER_PAGE), wanted]
        assert find_source_for_reference(sources, PASTED) is wanted

    def test_unknown_reference_finds_nothing(self) -> None:
        assert find_source_for_reference([_saved_source("s1")], "Hassela (X) AI:5 (1840-1845) Bild 7 / sid 8 (AID: v1.b7.s8, NAD: SE/HLA/9)") is None

    def test_plain_text_still_matches_by_substring(self) -> None:
        source = _saved_source("s1")
        assert find_source_for_reference([source], "AI:20b") is source

    def test_empty_text_finds_nothing(self) -> None:
        assert find_source_for_reference([_saved_source("s1")], "  ") is None

    def test_provider_reference_still_matches_exactly(self) -> None:
        source = Source(id="s", provider="X", source_type="other", title="T", provider_ref="ABC-123")
        assert find_source_for_reference([source], "abc-123") is source


class TestFilterSources:
    def test_full_pasted_reference_keeps_the_source(self) -> None:
        sources = [_saved_source("s1"), _saved_source("s2", OTHER_PAGE)]
        assert [s.id for s in filter_sources(sources, PASTED)] == ["s1"]

    def test_filter_looks_in_reference_text_and_archive_references(self) -> None:
        sources = [_saved_source("s1"), _saved_source("s2", OTHER_PAGE)]
        assert [s.id for s in filter_sources(sources, "bild: 164")] == ["s2"]
        assert [s.id for s in filter_sources(sources, "v135959.b163")] == ["s1"]

    def test_filter_is_case_insensitive_and_keeps_title_and_provider_matching(self) -> None:
        source = _saved_source("s1")
        assert filter_sources([source], "LJUSDAL") == [source]
        assert filter_sources([source], "arkiv digital") == [source]

    def test_empty_filter_keeps_everything_in_order(self) -> None:
        sources = [_saved_source("s1"), _saved_source("s2", OTHER_PAGE)]
        assert filter_sources(sources, "") == sources

    def test_no_match(self) -> None:
        assert filter_sources([_saved_source("s1")], "zzz") == []


# ---------------------------------------------------------------------------
# Usage numbers in one pass
# ---------------------------------------------------------------------------


def _event(eid: str, persons: list[str], *, event=None, date=None, place=None) -> Event:
    return Event(
        id=eid,
        type="birth",
        participants=[Participant(person_id=p, role="x") for p in persons],
        date=DateValue(value="1850", precision="year", source_refs=[_ref(date)]) if date else None,
        place=PlaceRef(place_id="pl", source_refs=[_ref(place)]) if place else None,
        source_refs=[_ref(event)] if event else [],
    )


class TestUsageByEvents:
    def test_gives_the_same_numbers_as_counting_each_source(self) -> None:
        events = [
            _event("e1", ["a", "b"], event="s1", date="s1"),   # cites s1 twice: one event
            _event("e2", ["b"], place="s2"),
            _event("e3", ["c"], event="s1", date="s2"),
            _event("e4", [], event="s3"),
        ]
        residences = [
            ResidenceFact(
                id="r1", person_id="d", place_id="pl",
                observations=[
                    Observation(source_ref=_ref("s1")),
                    Observation(source_ref=_ref("s1")),
                    Observation(source_ref=_ref("s4")),
                ],
            ),
        ]
        index = compute_usage_stats_by_source(events, residences)
        for source_id in ("s1", "s2", "s3", "s4", "unused"):
            expected = compute_usage_stats(source_id, events, residences)
            got = index.get(source_id) or UsageStats(0, 0)
            assert got == expected, source_id
            assert got.person_ids == expected.person_ids, source_id

    def test_matches_on_a_generated_project(self) -> None:
        data = generate_project(persons=400)
        index = compute_usage_stats_by_source(data.events, data.residences)
        assert index  # the generated project cites its sources
        for source in data.sources:
            expected = compute_usage_stats(source.id, data.events, data.residences)
            got = index.get(source.id) or UsageStats(0, 0)
            assert got == expected
            assert got.person_ids == expected.person_ids

    def test_empty(self) -> None:
        assert compute_usage_stats_by_source([], None) == {}


# ---------------------------------------------------------------------------
# The source editor's list
# ---------------------------------------------------------------------------


def _big_project(sources: int = 2500, events: int = 5000) -> ProjectData:
    persons = [Person(id=f"p{i}", sex="U", names=[Name(type="birth", given="A", surname="B")]) for i in range(50)]
    source_list = [
        Source(
            id=f"s{i}", provider="Arkiv Digital", source_type="church_book",
            title=f"Ljusdal AI:{i} Sida: {i}",
            reference_text=f"Ljusdal (X) AI:{i} (1871-1875) Bild: {i} Sida: {i}",
            arkivreferenser=[ArkivReferens("Arkiv Digital", f"v1.b{i}.s{i}")],
        )
        for i in range(sources)
    ]
    event_list = [
        _event(f"e{i}", [f"p{i % 50}"], event=f"s{i % sources}", date=f"s{(i * 7) % sources}")
        for i in range(events)
    ]
    return ProjectData(
        project=ProjectMetadata(title="Big"), persons=persons, events=event_list, sources=source_list,
    )


class TestSourceEditorList:
    def test_opening_and_filtering_a_large_project_is_fast(self) -> None:
        from slaktbusken.ui.editors.source_editor import SourceEditor

        data = _big_project()
        start = time.perf_counter()
        editor = SourceEditor(data)
        opened = time.perf_counter() - start
        assert editor._ui.source_list.count() == 2500
        assert opened < 5.0, f"opening took {opened:.1f} s"

        for text in ("L", "Lj", "Ljusdal AI:2", "Ljusdal (X) AI:20 (1871-1875) Bild 20 / sid 20 (AID: v1.b20.s20, NAD: SE/X/1)"):
            start = time.perf_counter()
            editor._ui.search_input.setText(text)
            assert time.perf_counter() - start < 2.0, text

    def test_typing_does_not_read_all_events_again(self) -> None:
        from slaktbusken.ui.editors import source_editor

        data = _big_project(sources=50, events=100)
        with patch.object(
            source_editor, "compute_usage_stats_by_source",
            wraps=source_editor.compute_usage_stats_by_source,
        ) as counted:
            editor = source_editor.SourceEditor(data)
            assert counted.call_count == 1
            for text in ("L", "Lj", "Lju", "Ljus"):
                editor._ui.search_input.setText(text)
            assert counted.call_count == 1

    def test_counts_in_the_list_are_unchanged(self) -> None:
        from slaktbusken.ui.editors.source_editor import SourceEditor

        data = _big_project(sources=20, events=60)
        editor = SourceEditor(data)
        for i in range(editor._ui.source_list.count()):
            item = editor._ui.source_list.item(i)
            source_id = item.data(0x0100)
            stats = compute_usage_stats(source_id, data.events, data.residences)
            assert f"[{stats.person_count} pers" in item.text()
            if stats.event_count:
                assert f"{stats.event_count} händ" in item.text()

    def test_list_filter_finds_a_source_by_its_pasted_reference(self) -> None:
        from slaktbusken.ui.editors.source_editor import SourceEditor

        data = ProjectData(
            project=ProjectMetadata(title="T"),
            sources=[_saved_source("s1"), _saved_source("s2", OTHER_PAGE)],
        )
        editor = SourceEditor(data)
        editor._ui.search_input.setText(PASTED)
        assert editor._ui.source_list.count() == 1
        assert editor._ui.source_list.item(0).data(0x0100) == "s1"

    def test_the_filter_button_uses_current_numbers_after_a_search(self) -> None:
        from slaktbusken.ui.editors.source_editor import SourceEditor

        data = _big_project(sources=5, events=10)
        editor = SourceEditor(data, source=data.sources[0])
        editor._ui.search_input.setText("Ljusdal")
        assert editor._filter_persons_button.isEnabled()


# ---------------------------------------------------------------------------
# "Sök" in the residence and event editors
# ---------------------------------------------------------------------------


def _project_with_source() -> ProjectData:
    person = Person(id="p1", sex="M", names=[Name(type="birth", given="A", surname="B")])
    return ProjectData(
        project=ProjectMetadata(title="T"),
        persons=[person],
        sources=[_saved_source("s1")],
    )


class TestSearchInResidenceEditor:
    def test_pasted_reference_selects_the_existing_source(self) -> None:
        from slaktbusken.ui.editors.residence_editor import ResidenceEditor

        editor = ResidenceEditor(_project_with_source(), person_id="p1")
        editor._ref_paste_input.setText(PASTED)
        with patch.object(editor, "_create_source_from_reference") as create:
            editor._on_lookup_reference()
        create.assert_not_called()
        assert editor._source_combo.currentData() == "s1"
        assert editor._ref_paste_input.text() == ""

    def test_unknown_reference_still_offers_a_new_source(self) -> None:
        from slaktbusken.ui.editors.residence_editor import ResidenceEditor

        editor = ResidenceEditor(_project_with_source(), person_id="p1")
        editor._ref_paste_input.setText(OTHER_PAGE)
        with patch.object(editor, "_create_source_from_reference") as create:
            editor._on_lookup_reference()
        create.assert_called_once_with(OTHER_PAGE)


class TestSearchInEventEditor:
    def test_pasted_reference_selects_the_existing_source(self) -> None:
        from slaktbusken.ui.editors.event_editor import EventEditor

        editor = EventEditor(_project_with_source(), subject_person_id="p1")
        editor._ref_paste_input.setText(PASTED)
        with patch.object(editor, "_create_source_from_reference") as create:
            editor._on_lookup_reference()
        create.assert_not_called()
        assert editor._ui.source_combo.currentData() == "s1"

    def test_unknown_reference_still_offers_a_new_source(self) -> None:
        from slaktbusken.ui.editors.event_editor import EventEditor

        editor = EventEditor(_project_with_source(), subject_person_id="p1")
        editor._ref_paste_input.setText(OTHER_PAGE)
        with patch.object(editor, "_create_source_from_reference") as create:
            editor._on_lookup_reference()
        create.assert_called_once_with(OTHER_PAGE)


# ---------------------------------------------------------------------------
# Media from the source editor opened in a Boende
# ---------------------------------------------------------------------------


class TestProjectFolderReachesTheSourceEditor:
    def _editor(self, folder: Path | None):
        from slaktbusken.ui.editors.residence_editor import ResidenceEditor

        data = _project_with_source()
        data.residences.append(
            ResidenceFact(
                id="r1", person_id="p1", place_id="pl",
                start=Endpoint(earliest="1871", latest="1871"),
                observations=[Observation(source_ref=_ref("s1"))],
            )
        )
        editor = ResidenceEditor(data, residence=data.residences[0], person_id="p1", project_folder=folder)
        editor._observations_table.setCurrentCell(0, 0)
        return editor

    def _opened_with(self, editor, method: str):
        from slaktbusken.ui.editors import source_editor

        fake = MagicMock()
        fake.saved_source = None
        with patch.object(source_editor, "SourceEditor", return_value=MagicMock(saved_source=None)) as cls, \
                patch("slaktbusken.ui.editors.residence_editor.QDialog") as dialog, \
                patch("slaktbusken.ui.editors.residence_editor.QVBoxLayout"):
            dialog.return_value.exec.return_value = 0
            getattr(editor, method)()
        return cls

    def test_open_source_passes_the_project_folder(self, tmp_path: Path) -> None:
        cls = self._opened_with(self._editor(tmp_path), "_on_open_source")
        assert cls.call_args.kwargs["project_folder"] == tmp_path

    def test_search_that_creates_a_source_passes_the_project_folder(self, tmp_path: Path) -> None:
        editor = self._editor(tmp_path)
        from slaktbusken.ui.editors import source_editor

        with patch.object(source_editor, "SourceEditor", return_value=MagicMock(saved_source=None)) as cls, \
                patch("slaktbusken.ui.editors.residence_editor.QDialog") as dialog, \
                patch("slaktbusken.ui.editors.residence_editor.QVBoxLayout"):
            dialog.return_value.exec.return_value = 0
            editor._create_source_from_reference(OTHER_PAGE)
        assert cls.call_args.kwargs["project_folder"] == tmp_path

    def test_person_editor_gives_the_residence_editor_the_folder(self, tmp_path: Path) -> None:
        import inspect
        import re

        from slaktbusken.ui.editors import person_editor

        source = inspect.getsource(person_editor.PersonEditor)
        call = re.search(r"ResidenceEditor\((.*?)\n        \)", source, re.S)
        assert call is not None
        assert "project_folder=self._project_folder" in call.group(1)

    def test_source_editor_with_a_folder_can_view_and_add_media(self, tmp_path: Path) -> None:
        from slaktbusken.ui.editors.source_editor import SourceEditor

        editor = SourceEditor(_project_with_source(), project_folder=tmp_path)
        with patch("slaktbusken.ui.editors.source_editor.QFileDialog.getOpenFileName", return_value=("", "")):
            editor._on_add_media()
        editor._on_view_media()
        assert "Inget projekt" not in editor._ui.status_label.text()

    def test_source_editor_without_a_folder_still_says_so(self) -> None:
        from slaktbusken.ui.editors.source_editor import SourceEditor

        editor = SourceEditor(_project_with_source())
        editor._on_add_media()
        assert "Inget projekt öppet" in editor._ui.status_label.text()
        editor._on_view_media()
        assert "kan inte visa media" in editor._ui.status_label.text()


# ---------------------------------------------------------------------------
# Offer to add the IDs the found source lacks
# ---------------------------------------------------------------------------

from PySide6.QtWidgets import QMessageBox  # noqa: E402

from slaktbusken.services.source_lookup import (  # noqa: E402
    add_references,
    find_identical_source,
    missing_references,
)

_ASK = "slaktbusken.ui.editors.source_reference_offer.QMessageBox.question"


def _without_ids(source_id: str = "s1") -> Source:
    """A source found by its reference text, saved without any archive IDs."""
    source = _saved_source(source_id)
    source.arkivreferens = ""
    source.arkivreferenser = []
    return source


class TestMissingReferences:
    def test_source_without_ids_lacks_both(self) -> None:
        missing = missing_references(_without_ids(), PASTED)
        assert [(r.leverantor_name, r.reference_value) for r in missing] == [
            ("Arkiv Digital", "v135959.b163.s379"),
            ("Nationell Arkivdatabas", "SE/HLA/1010113"),
        ]

    def test_only_the_missing_one_is_listed(self) -> None:
        source = _without_ids()
        source.arkivreferenser = [ArkivReferens("Arkiv Digital", "v135959.b163.s379")]
        assert [r.leverantor_name for r in missing_references(source, PASTED)] == [
            "Nationell Arkivdatabas"
        ]

    def test_complete_source_lacks_nothing(self) -> None:
        assert missing_references(_saved_source("s1"), PASTED) == []

    def test_a_different_value_for_a_provider_the_source_has_is_not_proposed(self) -> None:
        source = _without_ids()
        source.arkivreferenser = [ArkivReferens("Arkiv Digital", "v999.b1.s1")]
        assert [r.leverantor_name for r in missing_references(source, PASTED)] == [
            "Nationell Arkivdatabas"
        ]

    def test_the_old_single_field_counts_as_an_arkiv_digital_id(self) -> None:
        source = _without_ids()
        source.arkivreferens = "v135959.b163.s379"
        assert [r.leverantor_name for r in missing_references(source, PASTED)] == [
            "Nationell Arkivdatabas"
        ]

    def test_text_without_ids_or_unrecognised_text_lacks_nothing(self) -> None:
        assert missing_references(_without_ids(), "Ljusdal (X) AI:20b (1871-1875) Bild: 163 Sida: 379") == []
        assert missing_references(_without_ids(), "något helt annat") == []

    def test_adding_sets_the_references_and_the_main_one_without_duplicates(self) -> None:
        source = _without_ids()
        missing = missing_references(source, PASTED)
        add_references(source, missing)
        add_references(source, missing)  # twice: no duplicates
        assert [(r.leverantor_name, r.reference_value) for r in source.arkivreferenser] == [
            ("Arkiv Digital", "v135959.b163.s379"),
            ("Nationell Arkivdatabas", "SE/HLA/1010113"),
        ]
        assert source.arkivreferens == "v135959.b163.s379"
        assert missing_references(source, PASTED) == []

    def test_a_source_found_by_text_alone_is_identical(self) -> None:
        source = _without_ids()
        assert find_identical_source([source], PASTED) is source


class TestOfferInTheEditors:
    @pytest.fixture(params=["residence", "event"])
    def lookup(self, request):
        """(data, run) where run(text) searches in the chosen editor."""
        data = _project_with_source()
        data.sources[0] = _without_ids("s1")
        if request.param == "residence":
            from slaktbusken.ui.editors.residence_editor import ResidenceEditor

            editor = ResidenceEditor(data, person_id="p1")
            combo = editor._source_combo
        else:
            from slaktbusken.ui.editors.event_editor import EventEditor

            editor = EventEditor(data, subject_person_id="p1")
            combo = editor._ui.source_combo

        def run(text: str) -> None:
            editor._ref_paste_input.setText(text)
            with patch.object(editor, "_create_source_from_reference") as create:
                editor._on_lookup_reference()
            create.assert_not_called()

        return data, run, combo

    def test_yes_adds_the_missing_ids_and_selects_the_source(self, lookup) -> None:
        data, run, combo = lookup
        with patch(_ASK, return_value=QMessageBox.StandardButton.Yes) as ask:
            run(PASTED)
        ask.assert_called_once()
        message = ask.call_args.args[2]
        assert "v135959.b163.s379" in message
        assert "SE/HLA/1010113" in message
        assert "Riksarkivet" in message
        source = data.sources[0]
        assert {r.reference_value for r in source.arkivreferenser} == {
            "v135959.b163.s379", "SE/HLA/1010113",
        }
        assert combo.currentData() == "s1"

    def test_no_leaves_the_source_unchanged_but_still_selects_it(self, lookup) -> None:
        data, run, combo = lookup
        with patch(_ASK, return_value=QMessageBox.StandardButton.No):
            run(PASTED)
        assert data.sources[0].arkivreferenser == []
        assert data.sources[0].arkivreferens == ""
        assert combo.currentData() == "s1"

    def test_no_question_when_the_source_has_the_ids(self, lookup) -> None:
        data, run, _combo = lookup
        data.sources[0] = _saved_source("s1")
        with patch(_ASK) as ask:
            run(PASTED)
        ask.assert_not_called()

    def test_no_question_when_the_text_has_no_ids(self, lookup) -> None:
        _data, run, combo = lookup
        with patch(_ASK) as ask:
            run("Ljusdal (X) AI:20b (1871-1875) Bild: 163 Sida: 379")
        ask.assert_not_called()
        assert combo.currentData() == "s1"

    def test_no_question_for_a_loose_substring_match(self, lookup) -> None:
        # "AI:20b" only appears in the source; it is not the searched-for source.
        _data, run, combo = lookup
        with patch(_ASK) as ask:
            run("AI:20b")
        ask.assert_not_called()
        assert combo.currentData() == "s1"
