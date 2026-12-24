"""🎤-Knopf neben Textfeldern: Aufnahme starten/stoppen, erkannten Text ins Feld einfügen.

„Sprich jetzt“ erscheint erst, wenn das Mikrofon wirklich aufnimmt (vorher gingen beim ersten Diktat die ersten
Worte verloren: Bausteine laden + Mikrofon öffnen dauern gut eine Sekunde). Eingefügt wird immer am Ende des Feldes,
nie über eine Markierung hinweg."""

from __future__ import annotations

import time

from PySide6.QtCore import QPoint
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QPushButton, QTextEdit, QToolTip, QWidget

from app import kern, protokoll
from app.hintergrund import Hintergrund

_diktat = None          # ein gemeinsames Diktat-Objekt (Modell lädt nur einmal)
_hg: Hintergrund | None = None


def _hole_diktat():
    global _diktat
    if _diktat is None:
        m = kern.modul("diktat")
        if m is None:
            return None
        try:
            _diktat = m.Diktat(kern.werkstatt())
        except Exception:
            return None
    return _diktat


class DiktatKnopf(QPushButton):
    """``DiktatKnopf(ziel_widget)`` – ziel_widget: QLineEdit, QPlainTextEdit oder QTextEdit."""

    def __init__(self, ziel: QWidget, parent=None):
        super().__init__("🎤", parent)
        global _hg
        if _hg is None:
            _hg = Hintergrund()
        self.ziel = ziel
        self.setProperty("rolle", "mikro")
        self.setCheckable(True)
        self.setFixedSize(34, 34)
        self.setToolTip("Diktat: klicken, sprechen, nochmal klicken")
        self.setCursor(self.cursor())
        self.toggled.connect(self._umschalten)
        self._gesperrt = False
        self._startet = False            # Mikrofon wird gerade geöffnet
        self._stop_wartet = False        # schon wieder ausgeschaltet, bevor das Mikrofon offen war
        self._t_klick = 0.0

    def _sperren(self, grund: str):
        self._gesperrt = True
        self.blockSignals(True)
        self.setChecked(False)
        self.blockSignals(False)
        self.setEnabled(False)
        self.setToolTip("Diktat nicht möglich: " + grund)

    def _zeige(self, text: str):
        """Hinweis sichtbar direkt am Knopf (nicht nur als Tooltip beim Drüberfahren)."""
        self.setToolTip(text)
        QToolTip.showText(self.mapToGlobal(QPoint(0, self.height() + 4)), text, self)

    def _umschalten(self, an: bool):
        d = _hole_diktat()
        if d is None:
            self._sperren("Diktat-Baustein fehlt.")
            self._zeige("Diktat nicht möglich: Baustein fehlt.")
            return
        if an:
            self._startet, self._stop_wartet = True, False
            self._t_klick = time.monotonic()

            def fertig(ok, wert):
                self._startet = False
                if not ok:
                    self._stop_wartet = False
                    self.setText("🎤")
                    self.setEnabled(not self._gesperrt)
                    self.blockSignals(True)
                    self.setChecked(False)
                    self.blockSignals(False)
                    self._zeige("Diktat nicht möglich: " + str(wert).split(": ", 1)[-1])
                    protokoll.log("Diktat nicht möglich: " + str(wert).split(": ", 1)[-1])
                    return
                ms = round((time.monotonic() - self._t_klick) * 1000)
                protokoll.log(f"Diktat: Aufnahme läuft (Mikrofon nach {ms} ms bereit)")
                if self._stop_wartet:                       # schon wieder ausgeschaltet: jetzt erst anhalten
                    self._stop_wartet = False
                    self._anhalten(d)
                else:
                    self.setText("🎤")
                    self._zeige("🔴 Aufnahme läuft – sprich jetzt, dann nochmal klicken")
            def starten():
                ok, grund = d.verfuegbar()
                if not ok:
                    raise RuntimeError(grund)
                d.start()
            _hg.starte(starten, fertig=fertig)
            self.setText("⏳")
            self._zeige("⏳ Mikrofon wird geöffnet – gleich losreden, wenn „Aufnahme läuft“ erscheint …")
        elif self._startet:
            self._stop_wartet = True                            # erst anhalten, wenn das Mikrofon offen ist
            self.setEnabled(False)
            self.setText("⏳")
        else:
            self._anhalten(d)

    def _anhalten(self, d):
        self.setEnabled(False)
        self.setText("⏳")
        self._zeige("Erkenne Sprache …" if modell_bereit() else
                    "Sprachmodell wird einmalig geladen (≈ 480 MB) – bitte kurz warten …")

        def fertig(ok, wert):
            self.setText("🎤")
            if not self._gesperrt:
                self.setEnabled(True)
            self.setToolTip("Diktat: klicken, sprechen, nochmal klicken")
            if not ok:
                self._zeige("Diktat fehlgeschlagen: " + str(wert).split(": ", 1)[-1])
                protokoll.log("Diktat fehlgeschlagen: " + str(wert).split(": ", 1)[-1])
            elif wert:
                protokoll.log(f"Diktat: {len(str(wert).strip())} Zeichen erkannt")
                self._einfuegen(str(wert).strip())
            else:
                self._zeige("Nichts verstanden – bitte etwas lauter oder länger sprechen.")
        _hg.starte(d.stop, fertig=fertig)

    def _einfuegen(self, text: str):
        z = self.ziel
        if isinstance(z, QLineEdit):
            z.setText((z.text() + " " + text).strip())
        elif isinstance(z, (QPlainTextEdit, QTextEdit)):
            # immer ans Ende anhängen – insertPlainText allein würde eine Markierung im Feld überschreiben
            c = z.textCursor()
            c.clearSelection()
            c.movePosition(QTextCursor.End)
            alt = z.toPlainText()
            c.insertText(("" if not alt or alt.endswith((" ", "\n")) else " ") + text)
            z.setTextCursor(c)


def modell_bereit() -> bool:
    d = _diktat
    return bool(d is not None and getattr(d, "_modell", None) is not None)


def vorladen() -> None:
    """Whisper-Modell beim Programmstart im Hintergrund laden, damit das erste Diktat sofort geht."""
    global _hg
    d = _hole_diktat()
    if d is None or not hasattr(d, "modell_laden"):
        return
    if _hg is None:
        _hg = Hintergrund()

    def laden():
        d.modell_laden()
        d.verfuegbar()          # lädt auch die Audio-Bausteine vor: das erste „Aufnahme läuft“ kommt dann sofort
    _hg.starte(laden)
