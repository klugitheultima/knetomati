"""Bewertungsrunde (RU1): schmale Leiste in „Entscheiden“ und in der 3D-Ansicht.

„📋 Bewertungsrunde 3: 2 Rückgaben, 1 Abnahme · 4 Wünsche · endet in 4 min  [Runde fertig – an die KI]“

Sichtbar nur, solange eine Runde läuft (core/dienste/runden.py). Ein Zeitgeber prüft alle paar Sekunden den Stand
und schließt abgelaufene Runden ab (die Abschlussnachricht im Chat weckt die Modellbau-KI).
"""
from __future__ import annotations

import weakref

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout

from app import kern
from app.theme import FARBEN, GROESSE
from app.ui.bausteine import knopf, label

TAKT_MS = 5000
_LEISTEN: "weakref.WeakSet[RundenLeiste]" = weakref.WeakSet()    # alle Leisten (Entscheiden, 3D): gemeinsam neu zeigen


def leisten_text(st: dict) -> str:
    """Text der Leiste aus ``runden.stand``."""
    if not st.get("laeuft"):
        return ""
    t = f"📋 Bewertungsrunde {st.get('runde')}: {st.get('text') or 'noch kein Urteil'}"
    w = int(st.get("wuensche") or 0)
    if w:
        t += f" · {w} {'Wunsch' if w == 1 else 'Wünsche'}"
    rest = int(st.get("rest_s") or 0)
    t += f" · endet in {max(1, round(rest / 60))} min" if rest >= 60 else f" · endet in {rest} s"
    return t


def leisten_text_kurz(st: dict) -> str:
    """AU4: kurze Form für die gemeinsame Zeile mit „Wartet auf dich“ (3D-Ansicht): „📋 Runde 3: 2 Rückgaben · 4 min“."""
    if not st.get("laeuft"):
        return ""
    t = f"📋 Runde {st.get('runde')}: {st.get('text') or 'noch kein Urteil'}"
    rest = int(st.get("rest_s") or 0)
    return t + (f" · {max(1, round(rest / 60))} min" if rest >= 60 else f" · {rest} s")


class RundenLeiste(QFrame):
    """Zeigt die laufende Bewertungsrunde des aktuellen Projekts mit „Runde fertig – an die KI“."""

    def __init__(self, kontext):
        super().__init__()
        self.kontext = kontext
        self.setObjectName("rundenleiste")
        self.setStyleSheet(f"QFrame#rundenleiste {{ background: rgba(0, 229, 255, 22); border: 1px solid {FARBEN['cyan']}; "
                           f"border-radius: 10px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 5, 8, 5)
        h.setSpacing(10)
        self.text = label("", "fett", wort=True)
        self.text.setObjectName("rundenleiste_text")
        self.text.setStyleSheet(f"font-size: {GROESSE['basis']}px;")
        self.text.setToolTip("Alle Urteile, die du in einem Rutsch gibst, gehören zu einer Runde. Die KI liest die ganze "
                             "Runde – auch was du über andere Modelle sagst („wie beim …“) – und schreibt dir erst einen Plan.")
        h.addWidget(self.text, 1)
        self.b_fertig = knopf("Runde fertig – an die KI", "primaer", self.fertig,
                              ("Runde fertig", "Schließt die Bewertungsrunde ab: Die KI bekommt alle Rückgaben und Wünsche "
                                               "dieser Runde zusammen, schreibt dir eine Zusammenfassung und legt dann los. "
                                               "Ohne Klick endet die Runde nach 5 Minuten Pause von selbst."))
        self.b_fertig.setObjectName("rundenleiste_fertig")
        h.addWidget(self.b_fertig)
        self._kompakt = False
        self.hide()
        _LEISTEN.add(self)
        self._timer = QTimer(self)
        self._timer.setInterval(TAKT_MS)
        self._timer.timeout.connect(self.aktualisieren)
        self._timer.start()
        kontext.daten_geaendert.connect(self.aktualisieren)
        kontext.projekt_geaendert.connect(lambda *_: self.aktualisieren())
        self.aktualisieren()

    def aktualisieren(self, *_):
        p = getattr(self.kontext, "projekt", None)
        if not p:
            self.hide()
            return
        if kern.wert("runden.ablauf_pruefen", p, standard=[]):   # abgelaufen: Abschluss steht jetzt im Chat
            self.kontext.meldung.emit("Bewertungsrunde nach 5 Minuten Pause abgeschlossen – die KI hat sie bekommen.")
        st = kern.wert("runden.stand", p, standard={}) or {}
        self.setVisible(bool(st.get("laeuft")))
        if st.get("laeuft"):
            lang = leisten_text(st)
            self.text.setText(leisten_text_kurz(st) if self._kompakt else lang)
            self.text.setToolTip(lang + "\n\n" + self.TIP if self._kompakt else self.TIP)

    TIP = ("Alle Urteile, die du in einem Rutsch gibst, gehören zu einer Runde. Die KI liest die ganze Runde – auch was du "
           "über andere Modelle sagst („wie beim …“) – und schreibt dir erst einen Plan.")

    def kompakt(self, an: bool):
        """AU4: kurze Form (Text ohne Wünsche, Knopf „✓ Runde fertig“), wenn die Leiste neben „Wartet auf dich“ steht."""
        an = bool(an)
        if an == self._kompakt:
            return
        self._kompakt = an
        self.text.setWordWrap(not an)
        self.b_fertig.setText("✓ Runde fertig" if an else "Runde fertig – an die KI")
        self.layout().setContentsMargins(*((10, 2, 4, 2) if an else (12, 5, 8, 5)))
        self.aktualisieren()

    def ist_kompakt(self) -> bool:
        return self._kompakt

    def fertig(self):
        p = getattr(self.kontext, "projekt", None)
        if not p:
            return
        ok, m = kern.rufe("runden.abschliessen", p, "knopf")
        if ok and m:
            self.kontext.meldung.emit("Runde abgeschlossen – die KI liest jetzt alle Rückgaben zusammen und schreibt dir einen Plan.")
            try:
                self.kontext.chat_gesendet.emit({})
            except (AttributeError, RuntimeError, TypeError):
                pass
        elif not ok:
            self.kontext.meldung.emit(f"Runde nicht abgeschlossen: {m}")
        for l in list(_LEISTEN):
            try:
                l.aktualisieren()
            except RuntimeError:                   # Qt-Objekt schon weg
                pass
