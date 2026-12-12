"""Tests for the lineage border color palette."""

from __future__ import annotations

import colorsys
import math

import pytest

from slaktbusken.ui.lineage_palette import (
    MAX_GENERATIONS,
    all_line_ids,
    color_for,
    hue_range,
)

# Minimum CIE76 color difference between any two lines.
_MIN_DELTA_E = 10.0


def _rgb(hex_color: str) -> tuple[float, float, float]:
    return tuple(int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _lab(hex_color: str) -> tuple[float, float, float]:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in _rgb(hex_color))
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def _delta_e(a: str, b: str) -> float:
    return math.dist(_lab(a), _lab(b))


def _hue(hex_color: str) -> float:
    h, _l, _s = colorsys.rgb_to_hls(*_rgb(hex_color))
    return h * 360.0


def _in_band(hue: float, lo: float, hi: float) -> bool:
    return any(lo - 1.0 <= hue + shift <= hi + 1.0 for shift in (-360.0, 0.0, 360.0))


class TestLineIds:
    def test_there_are_fourteen_lines(self) -> None:
        lines = all_line_ids()
        assert len(lines) == 14
        assert len(set(lines)) == 14
        assert [len(x) for x in lines].count(1) == 2
        assert [len(x) for x in lines].count(2) == 4
        assert [len(x) for x in lines].count(3) == 8

    @pytest.mark.parametrize("bad", [(), ("X",), ("F", "M", "F", "M"), ("F", "")])
    def test_invalid_line_raises(self, bad: tuple[str, ...]) -> None:
        with pytest.raises(ValueError):
            color_for(bad)


@pytest.mark.parametrize("dark", [False, True])
class TestPalette:
    def test_every_line_gets_a_hex_color(self, dark: bool) -> None:
        for line in all_line_ids():
            c = color_for(line, dark)
            assert len(c) == 7 and c[0] == "#"
            int(c[1:], 16)

    def test_all_colors_are_distinct(self, dark: bool) -> None:
        lines = all_line_ids()
        for i, a in enumerate(lines):
            for b in lines[i + 1 :]:
                d = _delta_e(color_for(a, dark), color_for(b, dark))
                assert d >= _MIN_DELTA_E, (a, b, d)

    def test_child_hue_stays_in_parent_band(self, dark: bool) -> None:
        for line in all_line_ids():
            if len(line) == 1:
                continue
            lo, hi = hue_range(line[:-1])
            assert _in_band(_hue(color_for(line, dark)), lo, hi), line

    def test_paternal_and_maternal_sides_differ_in_hue(self, dark: bool) -> None:
        for line in all_line_ids():
            h = _hue(color_for(line, dark))
            if line[0] == "F":
                assert 160 <= h <= 280, line
            else:
                assert h >= 330 or h <= 65, line


def test_dark_theme_is_lighter() -> None:
    for line in all_line_ids():
        light = _lab(color_for(line, False))[0]
        dark = _lab(color_for(line, True))[0]
        assert dark > light, line


def test_max_generations_is_three() -> None:
    assert MAX_GENERATIONS == 3
