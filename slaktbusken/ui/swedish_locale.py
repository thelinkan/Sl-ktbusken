"""Centralized Swedish locale and terminology module for Släktbusken.

Provides:
    1. Swedish translations for all enum values (source types, place types,
       event types, relationship labels).
    2. Date formatting function (YYYY-MM-DD, Swedish convention).
    3. Number formatting function (comma decimal separator, space thousands separator).
    4. The Residence_Formatter: the single source of the Swedish wording for open
       and closed residence intervals, household roles and Observation spans.

This module is the single source of truth for Swedish genealogical terminology
used throughout the UI layer, ensuring consistency across editors, dialogs,
views, and reports.

Validates: Requirements 21.1, 21.2, 21.3, 21.4
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Iterable, Optional

from slaktbusken.model.residence import Endpoint, EndpointKind, classify_endpoint


# ---------------------------------------------------------------------------
# 21.3 — Swedish genealogical terminology
# ---------------------------------------------------------------------------

# Source types (källtyper)
SOURCE_TYPE_LABELS: dict[str, str] = {
    "church_book": "Kyrkobok",
    "database": "Databas",
    "death_notice": "Dödsannons",
    "newspaper": "Tidning",
    "photograph": "Fotografi",
    "census": "Folkräkning",
    "other": "Övrigt",
}

# More specific source type subtypes (church book series)
CHURCH_BOOK_SERIES_LABELS: dict[str, str] = {
    "AI": "Husförhörslängd",
    "CI": "Födelsebok",
    "FI": "Död- och begravningsbok",
    "E": "Lysnings- och vigselbok",
    "B": "Inflyttningslängd",
    "C": "Utflyttningslängd",
    "D": "Konfirmationsbok",
}

# Place types (platstyper)
PLACE_TYPE_LABELS: dict[str, str] = {
    "country": "Land",
    "county": "Län",
    "parish": "Socken",
    "church": "Kyrka",
    "cemetery": "Kyrkogård",
    "village": "By",
    "farm": "Gård",
    "school": "Skola",
}

# Event types — individual (individuella händelsetyper)
INDIVIDUAL_EVENT_TYPE_LABELS: dict[str, str] = {
    "adoption": "Adoption",
    "adoption_ended": "Adoption upphörde",
    "foster_home": "Fosterhem",
    "foster_home_ended": "Fosterhem upphörde",
    "baptism": "Dop",
    "birth": "Födelse",
    "blessing": "Välsignelse",
    "burial": "Begravning",
    "census": "Folkräkning",
    "confirmation": "Konfirmation",
    "cremation": "Kremering",
    "death": "Död",
    "emigration": "Emigration",
    "first_communion": "Första nattvarden",
    "flytt": "Flytt",
    "gender_correction": "Könskorrigering",
    "graduation": "Examen",
    "immigration": "Immigration",
    "name_change": "Namnbyte",
    "retirement": "Pension",
    "will": "Testamente",
    "custom_individual_event": "Anpassad individuell händelse",
}

# Event types — family (familjehändelsetyper)
FAMILY_EVENT_TYPE_LABELS: dict[str, str] = {
    "divorce": "Skilsmässa",
    "divorce_filed": "Skilsmässoansökan",
    "engagement": "Förlovning",
    "marriage": "Vigsel",
    "custom_family_event": "Anpassad familjehändelse",
}

# Combined event type labels
EVENT_TYPE_LABELS: dict[str, str] = {
    **INDIVIDUAL_EVENT_TYPE_LABELS,
    **FAMILY_EVENT_TYPE_LABELS,
}

# Display order of event types in the filter's event type combo (Requirement
# 10.16). Only used for sorting that combo; EVENT_TYPE_LABELS is unchanged.
EVENT_TYPE_DISPLAY_ORDER: tuple[str, ...] = (
    "birth",
    "baptism",
    "engagement",
    "marriage",
    "death",
    "burial",
    "flytt",
    "emigration",
    "immigration",
    "adoption",
    "adoption_ended",
    "foster_home",
    "foster_home_ended",
    "confirmation",
    "blessing",
    "cremation",
    "graduation",
    "census",
    "name_change",
    "retirement",
    "will",
    "divorce",
    "divorce_filed",
    "first_communion",
    "custom_individual_event",
    "custom_family_event",
)


def order_event_types(keys: Iterable[str]) -> list[str]:
    """Order type keys by EVENT_TYPE_DISPLAY_ORDER; unlisted keys follow in
    their given order. Duplicates are dropped."""
    unique = list(dict.fromkeys(keys))
    present = set(unique)
    listed = [k for k in dict.fromkeys(EVENT_TYPE_DISPLAY_ORDER) if k in present]
    listed_set = set(listed)
    return listed + [k for k in unique if k not in listed_set]


def ordered_event_type_items() -> list[tuple[str, str]]:
    """Return (key, label) pairs in display order.

    Keys of EVENT_TYPE_DISPLAY_ORDER come first (unknown keys skipped), then
    the remaining EVENT_TYPE_LABELS entries in their existing order.
    """
    return [(k, EVENT_TYPE_LABELS[k]) for k in order_event_types(EVENT_TYPE_LABELS)]

# Relationship labels (släktskapsbenämningar)
RELATIONSHIP_LABELS: dict[str, str] = {
    "father": "Far",
    "mother": "Mor",
    "husband": "Make",
    "wife": "Maka",
    "partner": "Partner",
    "make/maka": "Make/maka",
    "son": "Son",
    "daughter": "Dotter",
    "brother": "Bror",
    "sister": "Syster",
    "grandfather": "Farfar",
    "grandmother": "Farmor",
    "grandson": "Sonson",
    "granddaughter": "Sondotter",
    "uncle": "Farbror",
    "aunt": "Faster",
    "nephew": "Brorson",
    "niece": "Brordotter",
    "cousin": "Kusin",
    "spouse": "Make/Maka",
}

# Partner role labels (familjeroller)
PARTNER_ROLE_LABELS: dict[str, str] = {
    "father": "Far",
    "mother": "Mor",
    "husband": "Make",
    "wife": "Maka",
    "partner": "Partner",
    "make/maka": "Make/maka",
}

# Parentage type labels (föräldratyper)
PARENTAGE_TYPE_LABELS: dict[str, str] = {
    "biological": "Biologisk",
    "legal": "Juridisk",
    "adoptive": "Adoptiv",
    "foster": "Foster",
    "step": "Styv",
    "unknown_donor": "Okänd donator",
}

# Sex labels
SEX_LABELS: dict[str, str] = {
    "M": "Man",
    "F": "Kvinna",
    "X": "Annat",
    "U": "Okänt",
}

# Media types (mediatyper)
MEDIA_TYPE_LABELS: dict[str, str] = {
    "photo": "Foto",
    "source_image": "Källbild",
    "death_notice": "Dödsannons",
    "obituary": "Minnesruna",
    "funeral_program": "Begravningsprogram",
    "grave_photo": "Gravfoto",
    "map": "Karta",
    "logo": "Logotyp",
    "document": "Dokument",
}

# DNA test types
DNA_TEST_TYPE_LABELS: dict[str, str] = {
    "autosomal": "Autosomal",
    "y-dna": "Y-DNA",
    "mtdna": "mtDNA",
}

# Repository types (arkivtyper)
REPOSITORY_TYPE_LABELS: dict[str, str] = {
    "archive": "Arkiv",
    "library": "Bibliotek",
    "digital_archive": "Digitalt arkiv",
    "private_collection": "Privat samling",
    "church_archive": "Kyrkoarkiv",
    "museum": "Museum",
}

# Date precision labels
DATE_PRECISION_LABELS: dict[str, str] = {
    "day": "Dag",
    "month": "Månad",
    "year": "År",
    "approximate": "Ungefärlig",
}

# Source quality labels
SOURCE_QUALITY_LABELS: dict[str, str] = {
    "primary": "Primär",
    "secondary": "Sekundär",
    "tertiary": "Tertiär",
}

# Name type labels
NAME_TYPE_LABELS: dict[str, str] = {
    "birth": "Födelsenamn",
    "married": "Giftasnamn",
    "adopted": "Adoptivnamn",
    "alias": "Alias",
    "other": "Övrigt",
}

# Research case status labels (forskningsärendets status)
RESEARCH_STATUS_LABELS: dict[str, str] = {
    "open": "Öppen",
    "in_progress": "Pågår",
    "on_hold": "Vilande",
    "closed": "Avslutad",
}

# Research case priority labels
RESEARCH_PRIORITY_LABELS: dict[str, str] = {
    "low": "Låg",
    "normal": "Normal",
    "high": "Hög",
}

# Hypothesis assessment labels (hypotesens bedömning)
HYPOTHESIS_ASSESSMENT_LABELS: dict[str, str] = {
    "unassessed": "Ej bedömd",
    "possible": "Möjlig",
    "strong_support": "Starkt stöd",
    "confirmed": "Bekräftad",
    "rejected": "Avfärdad",
}

# Entity types a research case may be linked to
RESEARCH_ENTITY_TYPE_LABELS: dict[str, str] = {
    "person": "Person",
    "family": "Familj",
    "event": "Händelse",
    "place": "Plats",
    "source": "Källa",
    "media": "Media",
    "dna_match": "DNA-matchning",
    "dna_cluster": "DNA-kluster",
}


# ---------------------------------------------------------------------------
# Filter dialog labels (extend-filter spec, Requirement 24)
#
# Plain string constants only, so the Qt-free filter model can import them.
# Event type labels reuse EVENT_TYPE_LABELS and gender labels reuse SEX_LABELS;
# an event type without a label shows its key verbatim (get_event_type_label).
# ---------------------------------------------------------------------------

# Dialog title
FILTER_DIALOG_TITLE = "Filter"

# Tab titles
FILTER_TAB_GENERAL = "Allmänt"
FILTER_TAB_EVENTS_PLACES = "Händelser och platser"
FILTER_TAB_RELATIONSHIPS = "Släktskap"
FILTER_TAB_DNA_CLUSTERS = "DNA och Kluster"
FILTER_TAB_RESEARCH = "Forskningsärenden"
FILTER_TAB_WITH_COUNT = "{label} ({count})"

# Buttons
FILTER_BUTTON_OK = "OK"
FILTER_BUTTON_APPLY = "Verkställ"
FILTER_BUTTON_CANCEL = "Avbryt"

# Sidebar
FILTER_SIDEBAR_HEADING = "Aktiva filter ({count})"
FILTER_SIDEBAR_AND_NOTE = "Alla villkor kombineras med OCH"
FILTER_SIDEBAR_CLEAR_ALL = "Rensa alla filter"
FILTER_SIDEBAR_REMOVE_TOOLTIP = "Ta bort detta villkor"

# General tab
FILTER_FIELD_GIVEN = "Förnamn"
FILTER_FIELD_SURNAME = "Efternamn"
FILTER_FIELD_BIRTH_SURNAME = "Födelseefternamn"
FILTER_FIELD_TITLE = "Titel"
FILTER_FIELD_OCCUPATION = "Yrke"
FILTER_FIELD_NOTES = "Anteckningar"
FILTER_FIELD_GENDER = "Kön"
FILTER_GENDER_ALL = "Alla"

# Events and places tab
FILTER_FIELD_PLACE = "Plats"
FILTER_PLACE_PLACEHOLDER = "— Välj plats —"
FILTER_FIELD_SOURCE = "Källa"
FILTER_SOURCE_PLACEHOLDER = "— Välj källa —"
FILTER_MISSING_SOURCE = "(okänd källa)"
FILTER_EVENT_CONDITIONS_HEADING = "Händelsevillkor"
FILTER_ADD_CONDITION = "Lägg till villkor"
FILTER_REMOVE_CONDITION = "Ta bort"
FILTER_ADD_CONDITION_DISABLED_TOOLTIP = "Högst 20 händelsevillkor kan läggas till."

CONDITION_TYPE_LABELS: dict[str, str] = {
    "has": "Har",
    "missing": "Saknar",
    "multiple": "Flera",
}
FILTER_ALL_EVENT_TYPES = "Alla händelsetyper"
FILTER_DATE_FROM = "Från"
FILTER_DATE_TO = "Till"

FILTER_PLACE_OPTION_LABELS: dict[str, str] = {
    "empty": "—",
    "has": "Har plats",
    "missing": "Saknar plats",
    "specific": "Viss plats",
}
FILTER_SOURCE_OPTION_LABELS: dict[str, str] = {
    "all": "Alla",
    "has": "Har källa",
    "missing": "Saknar källa",
}
FILTER_CAUSE_OF_DEATH_OPTION_LABELS: dict[str, str] = {
    "all": "Alla",
    "has": "Har dödsorsak",
    "missing": "Saknar dödsorsak",
    "specific": "Viss dödsorsak",
}
FILTER_CAUSE_OF_DEATH_PLACEHOLDER = "Dödsorsak innehåller..."

# Relationships tab
FILTER_FIELD_BIOLOGICAL_PARENTS = "Biologiska föräldrar"
FILTER_BIOLOGICAL_PARENTS_LABELS: dict[str, str] = {
    "all": "Alla",
    "has_both": "Har båda",
    "missing_exactly_one": "Saknar exakt en",
    "missing_at_least_one": "Saknar minst en",
    "missing_both": "Saknar båda",
}
FILTER_FIELD_CHILDREN = "Barn"
FILTER_FIELD_PARTNERS = "Partner"
FILTER_FIELD_SIBLINGS = "Syskon"
FILTER_HAS_MISSING_LABELS: dict[str, str] = {
    "all": "Alla",
    "has": "Har",
    "missing": "Saknar",
}
FILTER_SIBLINGS_LABELS: dict[str, str] = {
    "all": "Alla",
    "has_biological": "Har biologiska",
    "has": "Har biologiska, adoptiv och/eller foster",
    "missing": "Saknar",
}
FILTER_ANCESTOR_SECTION = "Förfäder till"
FILTER_DESCENDANT_SECTION = "Efterkommande till"
FILTER_INCLUDE_ADOPTIVE = "Inkludera adoptivrelationer"
FILTER_INCLUDE_FOSTER = "Inkludera fosterrelationer"
FILTER_PERSON_PLACEHOLDER = "— Välj person —"
FILTER_MISSING_PERSON = "(saknad person)"
FILTER_NAMELESS_PERSON = "(namnlös person)"
FILTER_MISSING_PLACE = "(okänd plats)"

# DNA and clusters tab
FILTER_FIELD_DNA_PROFILE = "DNA-profil"
FILTER_DNA_PROFILE_LABELS: dict[str, str] = {
    "all": "Alla",
    "has": "Har DNA-profil",
    "missing": "Saknar DNA-profil",
}
FILTER_FIELD_DNA_MATCH = "DNA-träff med"
FILTER_FIELD_CLUSTER = "Kluster"
FILTER_CLUSTER_PLACEHOLDER = "Klusternamn..."

# Error messages ("{villkor}" and "{fält}" are filled in by the caller)
FILTER_ERROR_DATE_ORDER = "{villkor}: Från-datumet ligger efter till-datumet."
FILTER_ERROR_DATE_UNREADABLE = "{fält}: Datumet kunde inte läsas."
FILTER_ERROR_APPLY_FAILED = "Filtret kunde inte tillämpas."


# ---------------------------------------------------------------------------
# 21.4 — Swedish date formatting (YYYY-MM-DD)
# ---------------------------------------------------------------------------


def format_date(d: Optional[date | datetime | str]) -> str:
    """Format a date according to Swedish convention (YYYY-MM-DD).

    Accepts date objects, datetime objects, or ISO 8601 strings.
    Returns the date in YYYY-MM-DD format.

    Args:
        d: A date, datetime, or ISO string to format. None returns empty string.

    Returns:
        Formatted date string in YYYY-MM-DD format, or empty string if None.

    Examples:
        >>> format_date(date(2024, 3, 15))
        '2024-03-15'
        >>> format_date("2024-03-15")
        '2024-03-15'
        >>> format_date("2024-03")
        '2024-03'
        >>> format_date(None)
        ''
    """
    if d is None:
        return ""

    if isinstance(d, datetime):
        return d.strftime("%Y-%m-%d")
    elif isinstance(d, date):
        return d.strftime("%Y-%m-%d")
    elif isinstance(d, str):
        # Already in ISO format (YYYY, YYYY-MM, or YYYY-MM-DD), return as-is
        return d
    return str(d)


def format_date_range(start: Optional[str], end: Optional[str]) -> str:
    """Format a date range in Swedish style.

    Args:
        start: Start date string (YYYY-MM-DD or partial).
        end: End date string (YYYY-MM-DD or partial).

    Returns:
        Formatted range string, e.g. "2020-01-01 – 2024-12-31".
    """
    start_str = format_date(start) if start else "?"
    end_str = format_date(end) if end else "?"
    return f"{start_str} \u2013 {end_str}"


# ---------------------------------------------------------------------------
# Residence_Formatter — Swedish display of open and closed residence intervals
# ---------------------------------------------------------------------------

# The single separator between two rendered residence Endpoints: one en dash
# with no space before it and no space after it (Requirement 11.11). This is
# deliberately not format_date_range(), which spaces its dash and renders a
# missing side as "?".
RESIDENCE_INTERVAL_DASH = "\u2013"

# The whole-interval wording for two unknown Endpoints (Requirement 11.12).
RESIDENCE_UNKNOWN_PERIOD = "okänd period"

# The wording for a single unknown Endpoint (Requirement 11.5).
RESIDENCE_UNKNOWN_ENDPOINT = "okänt"


def _residence_bound(value: Optional[str]) -> str:
    """A stored Endpoint bound as displayed: trimmed, never truncated.

    Month precision keeps its ÅÅÅÅ-MM form and day precision its ÅÅÅÅ-MM-DD
    form (Requirement 11.13).
    """
    return "" if value is None else value.strip()


def format_residence_endpoint(ep: Endpoint) -> str:
    """Render one residence Endpoint in Swedish.

    The wording marker is determined solely by the Endpoint's classification,
    and the same wording is used at the start position and at the end position
    alike (Requirement 11.6):

    - exact date       → the bare stored value, e.g. "1840" (11.1)
    - only ``latest``  → "senast 1840" (11.2)
    - only ``earliest``→ "tidigast 1846" (11.3)
    - transition window→ "mellan 1838 och 1840" (11.4)
    - unknown          → "okänt" (11.5)

    Args:
        ep: The Endpoint to render.

    Returns:
        The rendered Endpoint string.

    Examples:
        >>> format_residence_endpoint(Endpoint(latest="1840"))
        'senast 1840'
        >>> format_residence_endpoint(Endpoint(earliest="1846"))
        'tidigast 1846'
        >>> format_residence_endpoint(Endpoint())
        'okänt'
    """
    kind = classify_endpoint(ep)
    earliest = _residence_bound(ep.earliest)
    latest = _residence_bound(ep.latest)

    if kind is EndpointKind.UNKNOWN:
        return RESIDENCE_UNKNOWN_ENDPOINT
    if kind is EndpointKind.EXACT:
        # Both bounds denote the same day interval, so either stored form reads
        # the same; the bare value carries no marker word (11.1, 11.6).
        return earliest or latest
    if kind is EndpointKind.OPEN_LATEST:
        return f"senast {latest}"
    if kind is EndpointKind.OPEN_EARLIEST:
        return f"tidigast {earliest}"
    return f"mellan {earliest} och {latest}"


def format_residence_interval(start: Endpoint, end: Endpoint) -> str:
    """Render a residence interval from its two Endpoints.

    Two unknown Endpoints render as "okänd period" with no separator
    (Requirement 11.12). Every other pair renders as the two Endpoint strings
    joined by exactly one en dash U+2013 with no surrounding space
    (Requirement 11.11). Because each position carries exactly the marker its
    own classification requires, the rendered string determines the
    classification pair, so all 16 ordered pairs are mutually distinguishable
    (Requirement 11.6).

    Args:
        start: The start Endpoint.
        end: The end Endpoint.

    Returns:
        The rendered interval string.

    Examples:
        >>> format_residence_interval(Endpoint("1840", "1840"), Endpoint("1846", "1846"))
        '1840–1846'
        >>> format_residence_interval(Endpoint(latest="1840"), Endpoint(earliest="1846"))
        'senast 1840–tidigast 1846'
        >>> format_residence_interval(Endpoint(), Endpoint())
        'okänd period'
    """
    if (
        classify_endpoint(start) is EndpointKind.UNKNOWN
        and classify_endpoint(end) is EndpointKind.UNKNOWN
    ):
        return RESIDENCE_UNKNOWN_PERIOD
    return (
        f"{format_residence_endpoint(start)}"
        f"{RESIDENCE_INTERVAL_DASH}"
        f"{format_residence_endpoint(end)}"
    )


def format_residence_line(
    place_display: str,
    start: Endpoint,
    end: Endpoint,
    role: str,
) -> str:
    """Render one residence as place, interval and household role.

    A non-empty *role* is appended after the interval as ", {role}" with the
    stored text unchanged; an empty *role* adds no separator and no trailing
    whitespace (Requirement 10.8).

    Args:
        place_display: The place display string, empty when unavailable.
        start: The start Endpoint.
        end: The end Endpoint.
        role: The stored `role_in_household` value.

    Returns:
        The rendered residence line.

    Examples:
        >>> format_residence_line("Ekeby", Endpoint(latest="1840"), Endpoint(), "piga")
        'Ekeby, senast 1840–okänt, piga'
    """
    parts = [part for part in (place_display, format_residence_interval(start, end)) if part]
    if role:
        parts.append(role)
    return ", ".join(parts)


def format_observation_span(observed_from: str, observed_to: str) -> str:
    """Render the span an Observation attests.

    Two differing years render as "1866–1870" and two equal years as "1866"
    (Requirement 11.9). A single present bound renders as that year alone, and
    two absent bounds render as an empty string.

    Args:
        observed_from: The Observation's `observed_from` value.
        observed_to: The Observation's `observed_to` value.

    Returns:
        The rendered span string.

    Examples:
        >>> format_observation_span("1866", "1870")
        '1866–1870'
        >>> format_observation_span("1866", "1866")
        '1866'
    """
    first = _residence_bound(observed_from)
    last = _residence_bound(observed_to)
    if not first:
        return last
    if not last or first == last:
        return first
    return f"{first}{RESIDENCE_INTERVAL_DASH}{last}"


# ---------------------------------------------------------------------------
# 21.4 — Swedish number formatting
# ---------------------------------------------------------------------------


def format_number(value: int | float, decimals: int = 0) -> str:
    """Format a number using Swedish conventions.

    Swedish number formatting uses:
    - Comma (,) as decimal separator
    - Non-breaking space as thousands separator

    Args:
        value: The numeric value to format.
        decimals: Number of decimal places (0 for integers).

    Returns:
        Formatted number string following Swedish conventions.

    Examples:
        >>> format_number(1234567)
        '1 234 567'
        >>> format_number(1234.5, decimals=2)
        '1 234,50'
        >>> format_number(0.5, decimals=1)
        '0,5'
        >>> format_number(1000000)
        '1 000 000'
    """
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return str(value)

    if decimals > 0:
        # Format with decimals
        formatted = f"{value:.{decimals}f}"
        integer_part, decimal_part = formatted.split(".")
    else:
        integer_part = str(int(round(value)))
        decimal_part = ""

    # Handle negative numbers
    negative = integer_part.startswith("-")
    if negative:
        integer_part = integer_part[1:]

    # Add space as thousands separator
    groups: list[str] = []
    while len(integer_part) > 3:
        groups.insert(0, integer_part[-3:])
        integer_part = integer_part[:-3]
    groups.insert(0, integer_part)

    # Use non-breaking space (\u00a0) as thousands separator
    result = "\u00a0".join(groups)

    # Add decimal part with comma separator
    if decimal_part:
        result += "," + decimal_part

    if negative:
        result = "-" + result

    return result


def format_percentage(value: float, decimals: int = 1) -> str:
    """Format a percentage value using Swedish conventions.

    Args:
        value: The percentage value (e.g. 75.5 for 75.5%).
        decimals: Number of decimal places.

    Returns:
        Formatted percentage string (e.g. "75,5 %").
    """
    return f"{format_number(value, decimals)}\u00a0%"


def format_cm(value: float, decimals: int = 1) -> str:
    """Format a centiMorgan value using Swedish conventions.

    Args:
        value: The cM value.
        decimals: Number of decimal places.

    Returns:
        Formatted cM string (e.g. "125,4 cM").
    """
    return f"{format_number(value, decimals)}\u00a0cM"


# ---------------------------------------------------------------------------
# Reverse lookups (Swedish label → internal key)
# ---------------------------------------------------------------------------


def source_type_from_label(label: str) -> Optional[str]:
    """Get internal source type key from Swedish display label.

    Args:
        label: The Swedish display label.

    Returns:
        The internal key, or None if not found.
    """
    reverse = {v: k for k, v in SOURCE_TYPE_LABELS.items()}
    return reverse.get(label)


def place_type_from_label(label: str) -> Optional[str]:
    """Get internal place type key from Swedish display label.

    Args:
        label: The Swedish display label.

    Returns:
        The internal key, or None if not found.
    """
    reverse = {v: k for k, v in PLACE_TYPE_LABELS.items()}
    return reverse.get(label)


def event_type_from_label(label: str) -> Optional[str]:
    """Get internal event type key from Swedish display label.

    Args:
        label: The Swedish display label.

    Returns:
        The internal key, or None if not found.
    """
    reverse = {v: k for k, v in EVENT_TYPE_LABELS.items()}
    return reverse.get(label)


def research_status_from_label(label: str) -> Optional[str]:
    """Get internal research status key from Swedish display label.

    Args:
        label: The Swedish display label.

    Returns:
        The internal key, or None if not found.
    """
    reverse = {v: k for k, v in RESEARCH_STATUS_LABELS.items()}
    return reverse.get(label)


def research_priority_from_label(label: str) -> Optional[str]:
    """Get internal research priority key from Swedish display label.

    Args:
        label: The Swedish display label.

    Returns:
        The internal key, or None if not found.
    """
    reverse = {v: k for k, v in RESEARCH_PRIORITY_LABELS.items()}
    return reverse.get(label)


def hypothesis_assessment_from_label(label: str) -> Optional[str]:
    """Get internal hypothesis assessment key from Swedish display label.

    Args:
        label: The Swedish display label.

    Returns:
        The internal key, or None if not found.
    """
    reverse = {v: k for k, v in HYPOTHESIS_ASSESSMENT_LABELS.items()}
    return reverse.get(label)


# ---------------------------------------------------------------------------
# Utility: get label with fallback
# ---------------------------------------------------------------------------


def get_event_type_label(event_type: str) -> str:
    """Get the Swedish label for an event type, with fallback to the key.

    Args:
        event_type: The internal event type key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return EVENT_TYPE_LABELS.get(event_type, event_type)


def get_source_type_label(source_type: str) -> str:
    """Get the Swedish label for a source type, with fallback to the key.

    Args:
        source_type: The internal source type key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return SOURCE_TYPE_LABELS.get(source_type, source_type)


def get_place_type_label(place_type: str) -> str:
    """Get the Swedish label for a place type, with fallback to the key.

    Args:
        place_type: The internal place type key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return PLACE_TYPE_LABELS.get(place_type, place_type)


def get_relationship_label(role: str) -> str:
    """Get the Swedish label for a relationship role, with fallback to the key.

    Args:
        role: The internal relationship role key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return RELATIONSHIP_LABELS.get(role, role)


def get_parentage_type_label(parentage_type: str) -> str:
    """Get the Swedish label for a parentage type, with fallback to the key.

    Args:
        parentage_type: The internal parentage type key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return PARENTAGE_TYPE_LABELS.get(parentage_type, parentage_type)


def get_media_type_label(media_type: str) -> str:
    """Get the Swedish label for a media type, with fallback to the key.

    Args:
        media_type: The internal media type key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return MEDIA_TYPE_LABELS.get(media_type, media_type)


def get_sex_label(sex: str) -> str:
    """Get the Swedish label for a sex value, with fallback to the key.

    Args:
        sex: The internal sex value (M, F, X, U).

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return SEX_LABELS.get(sex, sex)


def get_research_status_label(status: str) -> str:
    """Get the Swedish label for a research status, with fallback to the key.

    Args:
        status: The internal research status key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return RESEARCH_STATUS_LABELS.get(status, status)


def get_research_priority_label(priority: str) -> str:
    """Get the Swedish label for a research priority, with fallback to the key.

    Args:
        priority: The internal research priority key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return RESEARCH_PRIORITY_LABELS.get(priority, priority)


def get_hypothesis_assessment_label(assessment: str) -> str:
    """Get the Swedish label for a hypothesis assessment, with fallback to the key.

    Args:
        assessment: The internal hypothesis assessment key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return HYPOTHESIS_ASSESSMENT_LABELS.get(assessment, assessment)


def get_research_entity_type_label(entity_type: str) -> str:
    """Get the Swedish label for a research link entity type, with fallback to the key.

    Args:
        entity_type: The internal entity type key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return RESEARCH_ENTITY_TYPE_LABELS.get(entity_type, entity_type)


CANDIDATE_SECTION_LABELS = {
    "candidates": "Sammanslagningskandidater",
    "register": "Sammanslagningskandidater",
    "history": "Sammanslagningshistorik",
    "comments": "Kommentarer",
    "research_case": "Forskningsärende",
    "show_historical": "Visa historiska",
}


def get_candidate_assessment_label(assessment: str) -> str:
    """Get the Swedish label for a merge-candidate assessment, falling back to the key.

    Args:
        assessment: The internal assessment key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    from slaktbusken.model.merge_candidate import ASSESSMENT_LABELS_SV

    return ASSESSMENT_LABELS_SV.get(assessment, assessment)


def get_candidate_section_label(section: str) -> str:
    """Get the Swedish heading for a merge-candidate UI section, falling back to the key.

    Args:
        section: The internal section key.

    Returns:
        Swedish display label, or the key itself if not mapped.
    """
    return CANDIDATE_SECTION_LABELS.get(section, section)
