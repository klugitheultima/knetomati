"""🎤-Knopf neben Textfeldern: Aufnahme starten/stoppen, erkannten Text ins Feld einfügen."""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QPushButton, QTextEdit, QToolTip, QWidget

from app import kern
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
            def starten():
                ok, grund = d.verfuegbar()
                if not ok:
                    raise RuntimeError(grund)
                d.start()

            def fertig(ok, wert):
                if not ok:
                    self.blockSignals(True)
                    self.setChecked(False)
                    self.blockSignals(False)
                    self._zeige("Diktat nicht möglich: " + str(wert).split(": ", 1)[-1])
            _hg.starte(starten, fertig=fertig)
            self._zeige("🔴 Aufnahme läuft – sprich jetzt, dann nochmal klicken")
        else:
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
                elif wert:
                    self._einfuegen(str(wert).strip())
                else:
                    self._zeige("Nichts verstanden – bitte etwas lauter oder länger sprechen.")
            _hg.starte(d.stop, fertig=fertig)

    def _einfuegen(self, text: str):
        z = self.ziel
        if isinstance(z, QLineEdit):
            z.setText((z.text() + " " + text).strip())
        elif isinstance(z, (QPlainTextEdit, QTextEdit)):
            z.insertPlainText(("" if not z.toPlainText() or z.toPlainText().endswith((" ", "\n")) else " ") + text)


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
    _hg.starte(d.modell_laden)
