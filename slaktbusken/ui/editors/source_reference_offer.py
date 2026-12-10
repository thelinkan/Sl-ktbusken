"""Erbjud att lägga till arkivreferenser som saknas på en befintlig källa."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QWidget

from slaktbusken.model.source import Source
from slaktbusken.services.source_lookup import add_references, missing_references

#: Hur en leverantör visas i frågan. Nationell Arkivdatabas är Riksarkivets.
_PROVIDER_LABELS = {
    "nationell arkivdatabas": "Nationell Arkivdatabas (Riksarkivet)",
}


def offer_missing_references(parent: QWidget, source: Source, text: str) -> bool:
    """Ask whether to add the references of *text* that *source* lacks.

    Used when a pasted reference (for example from Arkiv Digital) has found an
    existing source. If the text carries an Arkiv Digital ID or a Riksarkivet
    (NAD) ID that the source does not have, the user is asked. On "Ja" they are
    added to *source* in place.

    Args:
        parent: Parent widget for the question.
        source: The existing source that matched.
        text: The text that was searched for.

    Returns:
        True if references were added.
    """
    missing = missing_references(source, text)
    if not missing:
        return False

    lines = "\n".join(
        f"  • {_PROVIDER_LABELS.get(ref.leverantor_name.casefold(), ref.leverantor_name)}: "
        f"{ref.reference_value}"
        for ref in missing
    )
    answer = QMessageBox.question(
        parent,
        "Lägg till saknade referenser",
        f"Källan \"{source.title or source.id}\" saknar följande referenser som "
        f"finns i texten du sökte med:\n\n{lines}\n\n"
        "Vill du lägga till dem i källan?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return False
    add_references(source, missing)
    return True
