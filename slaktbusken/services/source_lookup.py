"""Hitta befintliga källor utifrån inklistrad eller inskriven referenstext.

När en referens klistras in (till exempel från Arkiv Digital) skriver
källredigeraren om texten innan den sparas: ``(AID: ..., NAD: ...)`` tas bort
och ``Bild 163 / sid 379`` blir ``Bild: 163 Sida: 379``. Den inklistrade texten
är därför aldrig lika med den sparade. Den här modulen jämför i stället på det
som identifierar källan:

* den normaliserade referenstexten (samma text som sparas),
* Arkiv Digitals AID och andra leverantörers referenser (till exempel Rötter),
  som är unika per bild/sida,
* den inklistrade texten som den är.

Nationell Arkivdatabas (NAD) används inte för matchning: den pekar på hela
volymen och delas av alla sidor i den.

Pure module: no Qt, no I/O, no mutation of the sources.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from slaktbusken.model.source import ArkivReferens, Source
from slaktbusken.parsing.reference_parser import ParsedReference, parse_reference

#: Referenser som delas av många sidor och därför inte identifierar en källa.
_SHARED_PROVIDERS = frozenset({"nationell arkivdatabas"})

_WHITESPACE = re.compile(r"\s+")
_ARKIVDIGITAL_PREFIX = "arkivdigital:"


def _normalize(text: Optional[str]) -> str:
    """Lower-case *text* and collapse runs of whitespace."""
    return _WHITESPACE.sub(" ", (text or "").strip()).casefold()


def _strip_prefix(text: str) -> str:
    """Remove a leading ``ArkivDigital:`` (any case) from *text*."""
    text = text.strip()
    if text.lower().startswith(_ARKIVDIGITAL_PREFIX):
        return text[len(_ARKIVDIGITAL_PREFIX):].strip()
    return text


def _identifying_refs(parsed: ParsedReference) -> set[str]:
    """The normalised references of *parsed* that identify one image or page."""
    refs: set[str] = set()
    for ref in parsed.arkivreferenser:
        if _normalize(ref.leverantor_name) in _SHARED_PROVIDERS:
            continue
        value = _normalize(ref.reference_value)
        if value:
            refs.add(value)
    own = _normalize(parsed.arkivreferens)
    if own:
        refs.add(own)
    return refs


def _source_refs(source: Source) -> set[str]:
    """The normalised references that identify *source* (shared ones left out)."""
    refs: set[str] = set()
    for ref in source.arkivreferenser:
        if _normalize(ref.leverantor_name) in _SHARED_PROVIDERS:
            continue
        value = _normalize(ref.reference_value)
        if value:
            refs.add(value)
    own = _normalize(source.arkivreferens)
    if own:
        refs.add(own)
    return refs


def source_search_text(source: Source) -> str:
    """One lower-case string with everything a user may search a source by."""
    parts = [
        source.title,
        source.provider,
        source.reference_text,
        source.provider_ref,
        source.arkivreferens,
        *(ref.reference_value for ref in source.arkivreferenser),
    ]
    return "\n".join(_normalize(part) for part in parts if part)


def find_sources_for_reference(
    sources: Iterable[Source], text: str
) -> list[Source]:
    """Sources that are the one *text* refers to, by identity and not by substring.

    A source matches when its reference text or provider reference equals the
    typed text, or, if the text is a recognised reference, when it equals the
    normalised reference text the editor would save, or shares an image/page
    reference (such as Arkiv Digital's AID) with it.
    """
    typed = _normalize(_strip_prefix(text))
    if not typed:
        return []

    # Extra spaces (a line break or two spaces in a paste) must not stop the
    # reference from being recognised.
    parsed = parse_reference(_WHITESPACE.sub(" ", _strip_prefix(text)))
    wanted_text = {typed}
    wanted_refs: set[str] = set()
    if parsed is not None:
        wanted_text.add(_normalize(parsed.reference_text))
        wanted_refs = _identifying_refs(parsed)

    matches: list[Source] = []
    for source in sources:
        if (
            _normalize(source.reference_text) in wanted_text
            or _normalize(source.provider_ref) in wanted_text
            or (wanted_refs and _source_refs(source) & wanted_refs)
        ):
            matches.append(source)
    return matches


def find_identical_source(sources: Iterable[Source], text: str) -> Optional[Source]:
    """The source that *text* identifies (not merely contains), or ``None``."""
    matches = find_sources_for_reference(sources, text)
    return matches[0] if matches else None


def missing_references(source: Source, text: str) -> list[ArkivReferens]:
    """Archive references in the reference *text* that *source* lacks.

    Covers every reference the text carries, such as Arkiv Digital's AID and
    Nationell Arkivdatabas' (Riksarkivet's) NAD. A reference counts as lacking
    when *source* has no entry for that provider. A provider the source already
    has with another value is left alone, so a conflicting value is never
    proposed. *source* is left unchanged.

    Returns an empty list when *text* is not a recognised reference.
    """
    parsed = parse_reference(_WHITESPACE.sub(" ", _strip_prefix(text)))
    if parsed is None:
        return []

    have: set[str] = {
        _normalize(ref.leverantor_name)
        for ref in source.arkivreferenser
        if _normalize(ref.reference_value)
    }
    if _normalize(source.arkivreferens) and parsed.leverantor_name:
        # The older single field holds the main provider's reference.
        have.add(_normalize(parsed.leverantor_name))

    missing: list[ArkivReferens] = []
    for ref in parsed.arkivreferenser:
        provider = _normalize(ref.leverantor_name)
        if not _normalize(ref.reference_value) or provider in have:
            continue
        missing.append(
            ArkivReferens(
                leverantor_name=ref.leverantor_name,
                reference_value=ref.reference_value.strip(),
            )
        )
        have.add(provider)
    return missing


def add_references(source: Source, references: Iterable[ArkivReferens]) -> None:
    """Add *references* to *source*, in place, skipping any it already has.

    The main reference, the older single ``arkivreferens`` field, is set from
    the first reference when the source has none.
    """
    for ref in references:
        already = any(
            _normalize(existing.leverantor_name) == _normalize(ref.leverantor_name)
            and _normalize(existing.reference_value) == _normalize(ref.reference_value)
            for existing in source.arkivreferenser
        )
        if already:
            continue
        source.arkivreferenser.append(
            ArkivReferens(
                leverantor_name=ref.leverantor_name,
                reference_value=ref.reference_value,
            )
        )
        if not source.arkivreferens and _normalize(ref.leverantor_name) not in _SHARED_PROVIDERS:
            source.arkivreferens = ref.reference_value


def find_source_for_reference(
    sources: Iterable[Source], text: str
) -> Optional[Source]:
    """The existing source that *text* refers to, or ``None``.

    Tries, in order: an identical source (see :func:`find_sources_for_reference`),
    then a source whose reference text or title contains the typed text.
    """
    sources = list(sources)
    exact = find_sources_for_reference(sources, text)
    if exact:
        return exact[0]

    typed = _normalize(_strip_prefix(text))
    if not typed:
        return None
    for source in sources:
        if typed in _normalize(source.reference_text) or typed in _normalize(source.title):
            return source
    return None


def filter_sources(sources: Iterable[Source], text: str) -> list[Source]:
    """Sources that match the search *text* in the source list, in input order.

    A source is kept when the text appears in its title, provider, reference
    text, provider reference or archive references, or when the text is a
    full reference that identifies it (see :func:`find_sources_for_reference`).
    An empty text keeps everything.
    """
    sources = list(sources)
    typed = _normalize(_strip_prefix(text))
    if not typed:
        return sources

    identical = {id(s) for s in find_sources_for_reference(sources, text)}
    return [
        source
        for source in sources
        if id(source) in identical or typed in source_search_text(source)
    ]
