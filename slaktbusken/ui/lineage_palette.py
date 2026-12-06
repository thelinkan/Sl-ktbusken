"""Färgpalett för släktlinjefärgade kantlinjer i diagrammet.

En släktlinje identifieras av en tuppel av ``"F"`` (far) och ``"M"`` (mor),
räknat uppåt från huvudpersonen. ``("F",)`` är fadern, ``("F", "M")`` är
faderns mor och ``("F", "M", "F")`` är faderns mors far. Linjer är högst
``MAX_GENERATIONS`` långa.

Färgen byggs hierarkiskt så att linjen går att känna igen på färgen:

* Hue: faderns sida använder ett blått färgband och moderns sida ett
  rött/orange färgband. Varje generation delar sin förälders band i två
  halvor (far = nedre halvan, mor = övre halvan), så en förfaders färg ligger
  alltid inom sin förälders färgband.
* Mättnad: minskar något för varje generation.
* Ljushet: far-grenen blir något mörkare och mor-grenen något ljusare än
  basnivån, så att närliggande nyanser skiljer sig åt även när hue är lika.

Modulen är ren (ingen Qt) och returnerar färger som ``#rrggbb``.
"""

from __future__ import annotations

import colorsys
from itertools import product

#: Antal generationer (föräldrar, far-/morföräldrar, g-föräldrar) som får egen färg.
MAX_GENERATIONS = 3

#: Hue-band i grader. Moderns band går över 0° (rött) och normaliseras vid behov.
_HUE_BANDS: dict[str, tuple[float, float]] = {
    "F": (170.0, 270.0),
    "M": (-25.0, 55.0),
}

#: Mättnad per generation (index 0 = föräldrar).
_SATURATION = (0.80, 0.72, 0.64)

#: Skillnad i ljushet mot basnivån för far (-) och mor (+) per generation.
_LIGHTNESS_DELTA = (0.0, 0.06, 0.09)

#: Basljushet per tema.
_LIGHTNESS_BASE_LIGHT = 0.42
_LIGHTNESS_BASE_DARK = 0.62

_VALID_SIDES = ("F", "M")


def _validate(line_id: tuple[str, ...]) -> None:
    """Kontrollera att *line_id* är en giltig släktlinje.

    Raises:
        ValueError: Om linjen är tom, för lång eller innehåller andra
            tecken än ``"F"`` och ``"M"``.
    """
    if not line_id or len(line_id) > MAX_GENERATIONS:
        raise ValueError(f"Ogiltig släktlinje: {line_id!r}")
    if any(side not in _VALID_SIDES for side in line_id):
        raise ValueError(f"Ogiltig släktlinje: {line_id!r}")


def hue_range(line_id: tuple[str, ...]) -> tuple[float, float]:
    """Return the hue band (degrees, may be negative) of *line_id*.

    Each generation halves the band of its parent line.
    """
    _validate(line_id)
    lo, hi = _HUE_BANDS[line_id[0]]
    for side in line_id[1:]:
        mid = (lo + hi) / 2.0
        lo, hi = (lo, mid) if side == "F" else (mid, hi)
    return lo, hi


def color_for(line_id: tuple[str, ...], dark_theme: bool = False) -> str:
    """Return the border color of *line_id* as ``#rrggbb``.

    Args:
        line_id: Tuple of ``"F"``/``"M"``, 1 to ``MAX_GENERATIONS`` long.
        dark_theme: Use the lighter lightness range for dark themes.

    Raises:
        ValueError: If *line_id* is not a valid lineage.
    """
    lo, hi = hue_range(line_id)
    hue = ((lo + hi) / 2.0) % 360.0
    gen = len(line_id) - 1
    sign = -1.0 if line_id[-1] == "F" else 1.0
    base = _LIGHTNESS_BASE_DARK if dark_theme else _LIGHTNESS_BASE_LIGHT
    lightness = base + sign * _LIGHTNESS_DELTA[gen]
    r, g, b = colorsys.hls_to_rgb(hue / 360.0, lightness, _SATURATION[gen])
    return "#{:02x}{:02x}{:02x}".format(
        round(r * 255), round(g * 255), round(b * 255)
    )


def resolve_colors(
    lineages: dict[str, tuple[tuple[str, ...], ...]], dark_theme: bool = False
) -> dict[str, tuple[str, ...]]:
    """Turn per-person line ids into per-person border colors.

    Each distinct line is converted once, so the cost is proportional to the
    number of people plus 14.

    Args:
        lineages: Person id to one or two line ids, as returned by
            ``LineageColorService.compute``.
        dark_theme: Use the lighter lightness range for dark themes.

    Returns:
        Person id to one or two ``#rrggbb`` colors, father side first.
    """
    cache: dict[tuple[str, ...], str] = {}
    resolved: dict[str, tuple[str, ...]] = {}
    for person_id, line_ids in lineages.items():
        colors: list[str] = []
        for line_id in line_ids:
            if line_id not in cache:
                cache[line_id] = color_for(line_id, dark_theme)
            colors.append(cache[line_id])
        resolved[person_id] = tuple(colors)
    return resolved


def all_line_ids() -> list[tuple[str, ...]]:
    """Return every line id (2 + 4 + 8 = 14), ordered by generation."""
    lines: list[tuple[str, ...]] = []
    for length in range(1, MAX_GENERATIONS + 1):
        lines.extend(product(_VALID_SIDES, repeat=length))
    return lines
