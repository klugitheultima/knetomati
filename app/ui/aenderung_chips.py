"""„Was soll sich ändern?“ – klickbare Chips (Mehrfachauswahl) für Markierungen, Anmerkungen und Nachbessern.

Gespeichert wird eine Liste von Schlüsseln (``"arten": ["oberflaeche"]``). Alte Markierungen ohne ``arten``
bleiben gültig und zählen als „nicht angegeben“ (dann wird wie bisher neu geknetet).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from app.ui import hovercard

# Schlüssel, Symbol, Name, Erklärung (Hover-Karte)
ARTEN = (
    ("form", "◆", "Form / 3D", "Geometrie, Maße, Proportionen. Das Modell wird neu geknetet."),
    ("oberflaeche", "🎨", "Oberfläche & Farbe", "Materialien, Farbflecken, Schattierung. Die Form bleibt – "
                                                "nur die Farben werden auf der vorhandenen Version neu zugeordnet."),
    ("teile", "🧩", "Teile", "Etwas abtrennen, einen Baustein ersetzen, bewegliche Teile."),
    ("detailgrad", "▦", "Detailgrad", "Anzahl der Dreiecke, Löcher schließen, feiner oder gröber."),
)
SCHLUESSEL = tuple(a[0] for a in ARTEN)
NAME = {a[0]: a[2] for a in ARTEN}
SYMBOL = {a[0]: a[1] for a in ARTEN}


def normal(arten) -> list[str]:
    """Nur bekannte Schlüssel, Reihenfolge wie in ARTEN, ohne Doppelte (alte Daten: None → [])."""
    if not arten:
        return []
    if isinstance(arten, str):
        arten = [arten]
    s = {str(a) for a in arten}
    return [k for k in SCHLUESSEL if k in s]


def nur_oberflaeche(arten) -> bool:
    """True, wenn ausschließlich „Oberfläche & Farbe“ gewählt ist – dann nicht neu kneten."""
    return normal(arten) == ["oberflaeche"]


def kurztext(arten) -> str:
    """„Oberfläche & Farbe, Teile“ (leer, wenn nichts gewählt)."""
    return ", ".join(NAME[k] for k in normal(arten))


class AenderungsChips(QWidget):
    """Reihe klickbarer Chips; ``arten()`` liefert die gewählten Schlüssel."""

    geaendert = Signal(list)

    def __init__(self, arten=None, klein=False, spalten=2):
        super().__init__()
        h = QGridLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setHorizontalSpacing(6)
        h.setVerticalSpacing(6)
        self.knoepfe: dict[str, QPushButton] = {}
        for i, (k, sym, name, text) in enumerate(ARTEN):
            b = QPushButton(f"{sym} {name}".replace("&", "&&"))   # „&“ sonst als Tastenkürzel verschluckt
            b.setCheckable(True)
            b.setProperty("rolle", "chip")
            if klein:
                b.setProperty("klein", "true")
            b.setCursor(Qt.PointingHandCursor)
            b.setObjectName(f"chip_{k}")
            hovercard.karte(b, name, text, "", "Mehrere gleichzeitig möglich. Ohne Auswahl wird wie bisher neu geknetet.")
            b.toggled.connect(lambda _=False: self.geaendert.emit(self.arten()))
            h.addWidget(b, i // spalten, i % spalten)
            self.knoepfe[k] = b
        self.setze(arten)

    def arten(self) -> list[str]:
        return [k for k in SCHLUESSEL if self.knoepfe[k].isChecked()]

    def setze(self, arten):
        gew = set(normal(arten))
        for k, b in self.knoepfe.items():
            b.blockSignals(True)
            b.setChecked(k in gew)
            b.blockSignals(False)
        self.geaendert.emit(self.arten())

    def leeren(self):
        self.setze([])
