"""Tests for Filter_Dialog splitter persistence (extend-filter, task 6.2).

Feature: extend-filter, Property 7: Splitter width-split round-trips through save and restore

**Validates: Requirements 3.7, 3.8, 23.3, 25.10**
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from slaktbusken.model.filtering.splitter_state import (
    DEFAULT_SPLITTER_SIZES,
    MAX_PANE_WIDTH,
    MIN_SIDEBAR_WIDTH,
    MIN_TAB_PANE_WIDTH,
    restore_splitter_sizes,
    save_splitter_sizes,
)
from slaktbusken.model.project import ProjectData, ProjectMetadata
from slaktbusken.persistence.app_settings_io import AppSettings, AppSettingsService
from slaktbusken.persistence.file_io import FilePersistence

_KEY = "FilterDialog"

valid_sizes = st.tuples(
    st.integers(MIN_TAB_PANE_WIDTH, MAX_PANE_WIDTH),
    st.integers(MIN_SIDEBAR_WIDTH, MAX_PANE_WIDTH),
)

invalid_values = st.one_of(
    st.none(),
    st.text(max_size=10),
    st.floats(allow_nan=True, allow_infinity=True),
    st.booleans(),
    st.lists(st.integers(), max_size=5).filter(lambda v: len(v) != 2),
    st.tuples(st.text(max_size=5), st.text(max_size=5)),
    st.tuples(st.floats(), st.floats()),
    st.tuples(
        st.integers(-1000, MIN_TAB_PANE_WIDTH - 1), st.integers(-1000, 5000)
    ),
    st.tuples(
        st.integers(0, 5000), st.integers(-1000, MIN_SIDEBAR_WIDTH - 1)
    ),
    st.tuples(
        st.integers(MAX_PANE_WIDTH + 1, MAX_PANE_WIDTH * 10),
        st.integers(MIN_SIDEBAR_WIDTH, 500),
    ),
)


@pytest.fixture
def service(tmp_path: Path) -> AppSettingsService:
    """Service whose settings file lives under tmp_path, never in ~."""
    svc = AppSettingsService()
    svc.SETTINGS_PATH = tmp_path / ".slaktbusken" / "app_settings.json"
    return svc


def _reload(service: AppSettingsService) -> AppSettings:
    other = AppSettingsService()
    other.SETTINGS_PATH = service.SETTINGS_PATH
    return other.load()


class TestSplitterRoundTripProperty:
    """Feature: extend-filter, Property 7: Splitter width-split round-trips through save and restore"""

    @given(sizes=valid_sizes)
    @settings(max_examples=100)
    def test_restore_of_save_returns_same_sizes(self, sizes) -> None:
        """Feature: extend-filter, Property 7: Splitter width-split round-trips through save and restore"""
        assert restore_splitter_sizes(save_splitter_sizes(sizes)) == sizes

    @given(sizes=valid_sizes)
    @settings(max_examples=100)
    def test_round_trip_through_json(self, sizes) -> None:
        """Feature: extend-filter, Property 7: Splitter width-split round-trips through save and restore"""
        state = json.loads(json.dumps(save_splitter_sizes(sizes)))
        assert restore_splitter_sizes(state) == sizes

    @given(value=invalid_values)
    @settings(max_examples=100)
    def test_invalid_stored_value_gives_default(self, value) -> None:
        """Feature: extend-filter, Property 7: Splitter width-split round-trips through save and restore"""
        assert (
            restore_splitter_sizes({"splitter_sizes": value})
            == DEFAULT_SPLITTER_SIZES
        )

    @given(state=st.one_of(st.none(), st.integers(), st.text(), st.lists(st.integers())))
    @settings(max_examples=100)
    def test_non_dict_state_gives_default(self, state) -> None:
        """Feature: extend-filter, Property 7: Splitter width-split round-trips through save and restore"""
        assert restore_splitter_sizes(state) == DEFAULT_SPLITTER_SIZES


class TestSettingsFileRoundTrip:
    def test_saved_split_survives_settings_file(
        self, service: AppSettingsService
    ) -> None:
        settings_obj = AppSettings()
        settings_obj.filter_dialog_state[_KEY] = save_splitter_sizes((520, 200))
        service.save(settings_obj)

        loaded = _reload(service)
        assert restore_splitter_sizes(loaded.filter_dialog_state[_KEY]) == (520, 200)

    def test_old_settings_file_without_key_gives_default(
        self, service: AppSettingsService
    ) -> None:
        service.SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        service.SETTINGS_PATH.write_text(
            json.dumps({"startup_mode": "recent", "theme": "dark"}),
            encoding="utf-8",
        )
        loaded = service.load()
        assert loaded.filter_dialog_state == {}
        assert (
            restore_splitter_sizes(loaded.filter_dialog_state.get(_KEY))
            == DEFAULT_SPLITTER_SIZES
        )

    @pytest.mark.parametrize(
        "stored",
        [
            "nonsense",
            ["a", "b"],
            [100],
            [460, 180, 10],
            [10, 10],
            [-5, 400],
            [460.5, 180],
            [True, False],
            None,
            {"splitter_sizes": "wide"},
            {"splitter_sizes": [None, None]},
            {"splitter_sizes": [10 ** 9, 180]},
        ],
    )
    def test_invalid_stored_values_fall_back_to_default(
        self, service: AppSettingsService, stored
    ) -> None:
        entry = stored if isinstance(stored, dict) else {"splitter_sizes": stored}
        service.SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        service.SETTINGS_PATH.write_text(
            json.dumps({"filter_dialog_state": {_KEY: entry}}), encoding="utf-8"
        )
        loaded = service.load()
        assert (
            restore_splitter_sizes(loaded.filter_dialog_state.get(_KEY))
            == DEFAULT_SPLITTER_SIZES
        )

    def test_non_dict_filter_dialog_state_is_ignored(
        self, service: AppSettingsService
    ) -> None:
        service.SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        service.SETTINGS_PATH.write_text(
            json.dumps({"filter_dialog_state": ["x"]}), encoding="utf-8"
        )
        assert service.load().filter_dialog_state == {}


class TestProjectFileHasNoFilterState:
    def test_project_save_contains_no_filter_state(self, tmp_path: Path) -> None:
        settings_obj = AppSettings()
        settings_obj.filter_dialog_state[_KEY] = save_splitter_sizes((777, 333))

        path = tmp_path / "p.json.gz"
        FilePersistence.save(ProjectData(project=ProjectMetadata(title="T")), path)

        text = gzip.decompress(path.read_bytes()).decode("utf-8")
        assert "filter_dialog_state" not in text
        assert "splitter_sizes" not in text
        assert "FilterDialog" not in text
