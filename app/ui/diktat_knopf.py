"""🎤-Knopf neben Textfeldern: Aufnahme starten/stoppen, erkannten Text ins Feld einfügen.

„Sprich jetzt“ erscheint erst, wenn das Mikrofon wirklich aufnimmt (vorher gingen beim ersten Diktat die ersten
Worte verloren: Bausteine laden + Mikrofon öffnen dauern gut eine Sekunde). Eingefügt wird immer am Ende des Feldes,
nie über eine Markierung hinweg.

Abschicken während des Diktats: Jeder Abschicken-/Speichern-Knopf neben einem diktierbaren Feld läuft über
``wache(feld, aktion, knopf)`` bzw. ``nach_diktat(...)``. Läuft gerade eine Aufnahme (oder Übertragung), wird sie
beendet, „✍ wird übertragen …“ angezeigt, das Transkript angehängt und erst DANN die Aktion mit dem vollständigen Text
ausgeführt (``DiktatKnopf.fertig_dann``). Früher lief die Aktion sofort mit dem halben (oft leeren) Text, die Aufnahme
lief weiter und das Transkript landete später in einem schon geleerten/versteckten Feld."""

from __future__ import annotations

import time

import shiboken6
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
        ziel._diktat_knopf = self        # damit nach_diktat() den Knopf zum Feld findet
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
        self._uebertraegt = False        # Aufnahme beendet, Sprache wird erkannt
        self._danach = None              # (aktion, sperr_knopf, leer_ok, alter_text, war_aktiv) – nach dem Diktat ausführen
        self._verwerfen = False          # KW1: Eingabe abgebrochen – Aufnahme beenden, Erkanntes NICHT einfügen

    # ---------- Abschicken während des Diktats ----------
    def aktiv(self) -> bool:
        """Nimmt gerade auf, öffnet das Mikrofon oder überträgt noch."""
        return bool(self.isChecked() or self._startet or self._stop_wartet or self._uebertraegt)

    def fertig_dann(self, aktion, knopf: QWidget | None = None, leer_ok: bool = False) -> bool:
        """Aktion nach dem Diktat ausführen. Läuft nichts: sofort (True). Sonst Aufnahme beenden, Transkript anhängen
        und danach ``aktion()`` aufrufen (False). ``knopf`` (der Abschicken-Knopf) ist so lange gesperrt und zeigt
        „✍ wird übertragen …“. ``leer_ok=False``: bleibt das Feld leer, kommt ein Hinweis statt der Aktion."""
        if not self.aktiv():
            aktion()
            return True
        if self._danach is not None:          # schon eine Aktion vorgemerkt (Doppelklick, Enter): nicht doppelt
            return False
        alt = None
        if isinstance(knopf, QPushButton):
            alt = knopf.text()
            knopf.setText("✍ wird übertragen …")
        war = knopf.isEnabled() if knopf is not None else True
        if knopf is not None:
            knopf.setEnabled(False)
        self._danach = (aktion, knopf, leer_ok, alt, war)
        protokoll.log("Diktat: Abschicken gedrückt – Aufnahme wird beendet und übertragen")
        if self.isChecked():
            self.setChecked(False)            # -> _umschalten(False): anhalten bzw. auf das Mikrofon warten
        self.setText("✍")
        self._zeige("✍ wird übertragen … danach wird automatisch gespeichert")
        return False

    def verwerfen(self) -> bool:
        """KW1: Eingabe abgebrochen (✕, Abbrechen, Esc, Klick daneben). Läuft ein Diktat, wird die Aufnahme sauber
        beendet (Mikrofon zu), eine vorgemerkte Aktion entfällt und der erkannte Text landet NICHT im Feld.
        True, wenn etwas lief."""
        if not self.aktiv():
            return False
        self._verwerfen = True
        if self._danach is not None:
            _aktion, knopf, _leer, alt, war = self._danach
            self._danach = None
            if knopf is not None and shiboken6.isValid(knopf):
                if alt is not None:
                    knopf.setText(alt)
                knopf.setEnabled(war)
        protokoll.log("Diktat: Eingabe abgebrochen – Aufnahme wird beendet, nichts eingefügt")
        if self.isChecked():
            self.setChecked(False)            # -> _umschalten(False): anhalten bzw. auf das Mikrofon warten
        QToolTip.hideText()
        return True

    def _danach_ausfuehren(self, ok: bool, fehler: str = ""):
        if self._danach is None:
            return
        aktion, knopf, leer_ok, alt, war = self._danach
        self._danach = None
        if knopf is not None and shiboken6.isValid(knopf):
            if alt is not None:
                knopf.setText(alt)
            knopf.setEnabled(war)
        if not ok:
            t = f"Diktat fehlgeschlagen ({fehler}) – nichts abgeschickt, dein Text bleibt stehen."
            self._zeige(t)
            protokoll.log(t)
            return
        if not leer_ok and not self._feldtext().strip():
            t = "Nichts verstanden und das Feld ist leer – nichts gespeichert. Bitte nochmal sprechen oder tippen."
            self._zeige(t)
            protokoll.log(t)
            return
        aktion()

    def _feldtext(self) -> str:
        z = self.ziel
        if isinstance(z, QLineEdit):
            return z.text()
        if isinstance(z, (QPlainTextEdit, QTextEdit)):
            return z.toPlainText()
        return ""

    def hideEvent(self, e):
        """Dialog geschlossen / Seite gewechselt während der Aufnahme: Mikrofon nicht offen lassen – anhalten,
        Erkanntes landet trotzdem im Feld."""
        if not e.spontaneous() and self.isChecked():
            self.setChecked(False)
        super().hideEvent(e)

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
            self._startet, self._stop_wartet, self._verwerfen = True, False, False
            self._t_klick = time.monotonic()

            def fertig(ok, wert):
                if not shiboken6.isValid(self):
                    return
                self._startet = False
                if not ok:
                    self._stop_wartet = False
                    self._verwerfen = False
                    self.setText("🎤")
                    self.setEnabled(not self._gesperrt)
                    self.blockSignals(True)
                    self.setChecked(False)
                    self.blockSignals(False)
                    self._zeige("Diktat nicht möglich: " + str(wert).split(": ", 1)[-1])
                    protokoll.log("Diktat nicht möglich: " + str(wert).split(": ", 1)[-1])
                    self._danach_ausfuehren(False, "Mikrofon nicht nutzbar")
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
        self._uebertraegt = True
        self.setEnabled(False)
        if self._danach is not None:
            self.setText("✍")
            self._zeige("✍ wird übertragen … danach wird automatisch gespeichert" if modell_bereit() else
                        "✍ wird übertragen – Sprachmodell wird einmalig geladen (≈ 480 MB), dann wird gespeichert …")
        else:
            self.setText("⏳")
            self._zeige("Erkenne Sprache …" if modell_bereit() else
                        "Sprachmodell wird einmalig geladen (≈ 480 MB) – bitte kurz warten …")

        def fertig(ok, wert):
            if not shiboken6.isValid(self):
                return
            self._uebertraegt = False
            self.setText("🎤")
            if not self._gesperrt:
                self.setEnabled(True)
            self.setToolTip("Diktat: klicken, sprechen, nochmal klicken")
            if self._verwerfen:                       # KW1: Eingabe wurde abgebrochen – Erkanntes verwerfen
                self._verwerfen = False
                self._danach = None
                protokoll.log("Diktat: verworfen (Eingabe abgebrochen)")
                return
            if not ok:
                self._zeige("Diktat fehlgeschlagen: " + str(wert).split(": ", 1)[-1])
                protokoll.log("Diktat fehlgeschlagen: " + str(wert).split(": ", 1)[-1])
            elif wert:
                protokoll.log(f"Diktat: {len(str(wert).strip())} Zeichen erkannt")
                self._einfuegen(str(wert).strip())
            else:
                self._zeige("Nichts verstanden – bitte etwas lauter oder länger sprechen.")
            self._danach_ausfuehren(ok, "" if ok else str(wert).split(": ", 1)[-1])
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


def nach_diktat(feld: QWidget, aktion, knopf: QWidget | None = None, leer_ok: bool = False) -> bool:
    """Aktion sofort ausführen – oder, falls ins Feld gerade diktiert wird, erst nach der Übertragung (siehe Modulkopf)."""
    k = getattr(feld, "_diktat_knopf", None)
    if k is None or not shiboken6.isValid(k):
        aktion()
        return True
    return k.fertig_dann(aktion, knopf, leer_ok)


def wache(feld: QWidget, aktion, knopf=None, leer_ok: bool = False):
    """Slot für clicked/returnPressed: ``knopf`` darf ein Widget oder eine Funktion sein, die es liefert
    (wenn der Knopf erst danach gebaut wird)."""
    def slot(*_):
        kn = knopf() if callable(knopf) and not isinstance(knopf, QWidget) else knopf
        return nach_diktat(feld, aktion, kn, leer_ok)
    return slot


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
