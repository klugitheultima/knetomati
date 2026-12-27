"""Nachtbetrieb in der Oberfläche: Schalter, regelmäßige Prüfung, Countdown, Ausschalten, Morgen-Zusammenfassung.

Die Logik (Zustand, Wach-Sperren, Prüfregeln, Ausschaltbefehl, Sicherheitssperren) steckt in
``core/dienste/nachtbetrieb.py``; hier nur Taktgeber und Anzeige.

Ablauf: Schalter an → alle 30 s prüfen (Jobs der Warteschlange, abholbare Freigaben, Wach-Sperren). Zwei freie Prüfungen
hintereinander → Countdown-Dialog (120 s, „Nicht ausschalten“). Abgelaufen → letzte Prüfung → Programm sauber beenden
→ ``systemctl poweroff`` (Ausweichbefehle siehe core). Fehler-Jobs verhindern das Ausschalten nicht.
In Testumgebungen (Temp-/fremde Werkstatt, offscreen, KNETOMATI_KEIN_AUSSCHALTEN=1) nur „würde jetzt ausschalten“.

Fenster schließen bei eingeschaltetem Nachtbetrieb (``Hauptfenster.closeEvent`` / ``app/beenden.py``): Der Dialog sagt
„Nachtbetrieb ist an – der Rechner geht aus, wenn alles fertig ist“. „Fertig machen / im Hintergrund warten“ versteckt
das Fenster (Symbol im Systembereich); das Programm läuft weiter, knetet neue Freigaben und wartet auch auf
Wach-Sperren. Dieser Taktgeber bleibt dabei aktiv und schaltet wie gewohnt mit Countdown aus. So gibt es nie einen
zweiten Wächter: Ein neuer Programmstart holt nur das versteckte Fenster nach vorn (Einzelinstanz).
„Rechner bleibt an“ schaltet den Nachtbetrieb aus und beendet sofort.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout

from app import kern, protokoll, schnellstart
from core.dienste import nachtbetrieb as kern_nb

HILFE = ("Arbeitet alle freigegebenen Aufträge ab, wartet auf laufende KI-Arbeit (Wach-Sperren) "
         "und schaltet danach den Rechner aus.")


def abholbare_freigaben(kontext) -> list[tuple[str, str]]:
    """Freigegebene KI-Aufträge, die schnellstart.abholen() einreihen würde (mit Bild). Ohne Warteschlange: keine."""
    if getattr(kontext, "warteschlange", None) is None:
        return []
    aus = []
    for p in kern.wert("projekte.liste", standard=[]) or []:
        for a in kern.wert("auftraege.liste", p["id"], "freigegeben", standard=[]) or []:
            if a.get("weg") != "ki" or a.get("status") != "freigegeben" or a.get("geparkt"):   # PK1: geparkt
                continue
            try:
                if schnellstart._bild_fuer_auftrag(p["id"], a) is None:
                    continue
            except Exception:  # noqa: BLE001
                continue
            aus.append((p["id"], a["id"]))
    return aus


def _mmss(s: float) -> str:
    s = max(0, int(round(s)))
    return f"{s // 60}:{s % 60:02d}"


def _ohne_bildschirm() -> bool:
    return QApplication.platformName() in ("offscreen", "minimal")


# ---------------------------------------------------------------------------------------------- Countdown
class CountdownDialog:
    """Großer, nicht-modaler Countdown „Alles fertig – der Rechner schaltet sich in 2:00 aus“ mit „Nicht ausschalten“."""

    def __init__(self, eltern, sekunden: int, abgebrochen, abgelaufen):
        from app.ui.bausteine import knopf, label
        from app.ui.dialoge import _Dialog
        self._abgebrochen, self._abgelaufen = abgebrochen, abgelaufen
        self._ende = time.monotonic() + sekunden
        self._fertig = False
        d = _Dialog(eltern, "Nachtbetrieb", 640)
        d.setModal(False)
        d.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.text = label("", "h1", wort=True)
        self.text.setAlignment(Qt.AlignCenter)
        self.text.setStyleSheet("font-size: 34px; font-weight: 800; padding: 18px 4px;")
        d.l.addWidget(self.text)
        d.l.addWidget(label("Alle Aufträge sind fertig, keine KI-Sitzung arbeitet mehr. "
                            "Fehler stehen im Protokoll und kommen morgen als Zusammenfassung.", "dim", wort=True))
        d.l.addSpacing(10)
        self.knopf = knopf("Nicht ausschalten", "primaer", self.abbrechen)
        self.knopf.setMinimumHeight(78)
        self.knopf.setStyleSheet("font-size: 26px; font-weight: 800; padding: 10px 28px;")
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(self.knopf)
        h.addStretch(1)
        d.l.addLayout(h)
        d.rejected.connect(self.abbrechen)               # Esc / Fenster zu = nicht ausschalten
        self.dialog = d
        self._timer = QTimer(d)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)
        self._tick()
        self._timer.start()
        d.show()
        d.raise_()
        d.activateWindow()
        self.knopf.setFocus()

    def rest(self) -> float:
        return max(0.0, self._ende - time.monotonic())

    def _tick(self):
        if self._fertig:
            return
        r = self.rest()
        self.text.setText(f"Alles fertig – der Rechner schaltet sich in {_mmss(r)} aus")
        if r <= 0:
            self._schliessen()
            self._abgelaufen()

    def abbrechen(self):
        if self._fertig:
            return
        self._schliessen()
        self._abgebrochen()

    def _schliessen(self):
        self._fertig = True
        self._timer.stop()
        try:
            self.dialog.rejected.disconnect(self.abbrechen)
        except (RuntimeError, TypeError):
            pass
        self.dialog.close()
        self.dialog.deleteLater()


# ---------------------------------------------------------------------------------------------- Steuerung
class Nachtbetrieb(QObject):
    """Taktgeber des Nachtbetriebs. Alles Austauschbare kommt von außen (Tests)."""

    anzeige = Signal(str, str)            # (kurz für die Statuszeile, ausführlich für die Hover-Karte); "" = aus
    ausgeschaltet = Signal()              # Nachtbetrieb ist aus (Abbruch, Testumgebung) → Schalter zurücksetzen

    def __init__(self, eltern, kontext, melde=None, beenden=None, freigaben=None, intervall_ms: int | None = None,
                 countdown_s: int | None = None, ausfuehren=None, gesperrt=None):
        super().__init__(eltern)
        self.eltern, self.kontext = eltern, kontext
        self._melde = melde or (lambda t, art=None: protokoll.log(t))
        self._beenden = beenden or (lambda: None)
        self._freigaben = freigaben or (lambda: abholbare_freigaben(kontext))
        self._ausfuehren = ausfuehren
        self._gesperrt = gesperrt or (lambda: kern_nb.ausschalten_gesperrt()
                                      or ("ohne Bildschirm (offscreen)" if _ohne_bildschirm() else None))
        self.countdown_s = kern_nb.COUNTDOWN_S if countdown_s is None else countdown_s
        self.waechter = kern_nb.Waechter()
        self.countdown: CountdownDialog | None = None
        self.letzte: dict = {}
        self.timer = QTimer(self)
        self.timer.setInterval(intervall_ms or kern_nb.PRUEF_INTERVALL_S * 1000)
        self.timer.timeout.connect(self.pruefen)
        self._anzeige_timer = QTimer(self)                # Countdown in der Statuszeile mitzählen
        self._anzeige_timer.setInterval(1000)
        self._anzeige_timer.timeout.connect(self._anzeigen)

    # ---- Schalter
    def ist_an(self) -> bool:
        return kern_nb.ist_an()

    def setze(self, an: bool, grund: str = "Schalter"):
        kern_nb.setze_an(an, grund)
        self.waechter.zuruecksetzen()
        if an:
            self.timer.start()
            self.pruefen()
        else:
            self.timer.stop()
            self._countdown_weg()
            self.letzte = {}
            self.anzeige.emit("", "")

    def stoppen(self):
        """Beim Programmende: nur die Taktgeber anhalten (Zustand bleibt gespeichert)."""
        self.timer.stop()
        self._anzeige_timer.stop()
        self._countdown_weg()

    # ---- Ereignisse der Warteschlange
    def job_ereignis(self, e: dict):
        job = (e or {}).get("job")
        if job:
            kern_nb.job_merken(job)

    # ---- Prüfen
    def _jobs(self) -> list[dict]:
        ws = getattr(self.kontext, "warteschlange", None)
        try:
            return list(ws.liste()) if ws is not None and hasattr(ws, "liste") else []
        except Exception as e:  # noqa: BLE001
            kern_nb.protokoll(f"Warteschlange nicht lesbar: {e}")
            return []

    def _stand(self) -> dict:
        try:
            fr = self._freigaben()
        except Exception as e:  # noqa: BLE001
            kern_nb.protokoll(f"Freigaben nicht lesbar: {e}")
            fr = []
        return kern_nb.pruefen(self._jobs(), fr)

    def pruefen(self) -> dict:
        if not kern_nb.ist_an():
            self.timer.stop()
            return {}
        erg = self._stand()
        self.letzte = erg
        kern_nb.pruefung_merken(erg)
        bereit = self.waechter.schritt(erg)
        if self.countdown is not None and not erg["frei"]:      # neue Arbeit während des Countdowns: weiter warten
            kern_nb.protokoll(f"Countdown abgebrochen, es gibt wieder Arbeit ({erg['text']})")
            self._countdown_weg()
        elif bereit and self.countdown is None:
            self._countdown_starten()
        self._anzeigen()
        return erg

    # ---- Anzeige
    def _anzeigen(self):
        if not kern_nb.ist_an():
            self.anzeige.emit("", "")
            return
        erg = self.letzte or {}
        if self.countdown is not None:
            kurz = f"🌙 Alles fertig – schaltet in {_mmss(self.countdown.rest())} aus"
        elif erg.get("frei"):
            kurz = "🌙 Alles fertig – prüft noch einmal, dann Countdown"
        else:
            kurz = f"🌙 Nachtbetrieb {erg.get('text', 'prüft …')}"
        zeilen = [kurz.replace("🌙 ", "")]
        for s in erg.get("sperren", []):
            zeilen.append(f"• Wach-Sperre {s['wer']}" + (f" bis {str(s['bis'])[11:16]}" if s.get("bis") else " (ohne Ende, höchstens 12 h)")
                          + (f", Prozess {s['pid']}" if s.get("pid") else ""))
        zeilen.append("Fehler halten den Nachtbetrieb nicht auf; sie stehen morgen in der Zusammenfassung.")
        self.anzeige.emit(kurz, "\n".join(zeilen))

    # ---- Countdown & Ausschalten
    def _countdown_starten(self):
        kern_nb.protokoll(f"Alles fertig (2 Prüfungen hintereinander) – Countdown {self.countdown_s} s")
        self.countdown = CountdownDialog(self.eltern, self.countdown_s, self.abbrechen, self._abgelaufen)
        self._anzeige_timer.start()

    def _countdown_weg(self):
        c, self.countdown = self.countdown, None
        self._anzeige_timer.stop()
        if c is not None and not c._fertig:
            c._schliessen()

    def abbrechen(self):
        """„Nicht ausschalten“: Nachtbetrieb aus, Rechner bleibt an."""
        self.countdown = None
        self._anzeige_timer.stop()
        kern_nb.protokoll("Countdown: „Nicht ausschalten“ gedrückt")
        self.setze(False, "im Countdown abgebrochen")
        self.ausgeschaltet.emit()
        self._melde("Nachtbetrieb ist aus – der Rechner bleibt an.", "info")

    def _abgelaufen(self):
        self.countdown = None
        self._anzeige_timer.stop()
        erg = self._stand()                                  # letzte Prüfung direkt vor dem Ausschalten
        if not erg["frei"]:
            kern_nb.protokoll(f"Countdown abgelaufen, aber es gibt wieder Arbeit ({erg['text']}) – wartet weiter")
            self.waechter.zuruecksetzen()
            self.letzte = erg
            self._anzeigen()
            return
        self.ausschalten_jetzt()

    def ausschalten_jetzt(self) -> dict:
        grund = "Nachtbetrieb: alle Aufträge fertig, keine Wach-Sperre"
        gesperrt = self._gesperrt()
        if gesperrt:
            kern_nb.protokoll(f"würde jetzt ausschalten ({grund}) – gesperrt: {gesperrt}")
            kern_nb.nacht_abschliessen(False, f"Testumgebung: {gesperrt}")
            self.setze(False, "würde ausschalten (Testumgebung)")
            self.ausgeschaltet.emit()
            self._melde(f"Nachtbetrieb: würde jetzt ausschalten ({gesperrt}).", "warn")
            return {"ok": False, "gesperrt": gesperrt}
        kern_nb.nacht_abschliessen(True)
        self.timer.stop()
        try:
            self._beenden()                                  # Programm sauber beenden (Warteschlange, ComfyUI, Blender)
        except Exception as e:  # noqa: BLE001
            kern_nb.protokoll(f"Beenden vor dem Ausschalten: {type(e).__name__}: {e}")
        erg = kern_nb.rechner_ausschalten(grund, self._ausfuehren, ohne_sperre=self._ausfuehren is not None)
        if not erg.get("ok"):
            kern_nb.ausschalten_fehlgeschlagen("Ausschalten hat nicht geklappt – siehe logs/nachtbetrieb.log"
                                               if not erg.get("gesperrt") else f"gesperrt: {erg['gesperrt']}")
        app = QApplication.instance()
        if app is not None and self._ausfuehren is None:
            app.quit()
        return erg


# ---------------------------------------------------------------------------------------------- Einbau
def einrichten(fenster, autostart: bool = True) -> Nachtbetrieb:
    """Verbindet Schalter (fenster.nacht), Statuszeile (fenster.f_nacht) und Warteschlange mit dem Nachtbetrieb."""
    from app.ui import hovercard

    def beenden():
        fenster._jetzt_beenden = True                     # vorhandener Beenden-Weg: closeEvent → _aufraeumen
        fenster.close()

    nb = Nachtbetrieb(fenster, fenster.kontext, melde=fenster.melde, beenden=beenden)
    schalter, zeile = fenster.nacht, getattr(fenster, "f_nacht", None)

    def anzeige(kurz: str, lang: str):
        if zeile is not None:
            zeile.setText(kurz)
            zeile.setVisible(bool(kurz))
            hovercard.karte(zeile, "Nachtbetrieb", lang)
        if kurz:
            hovercard.karte(schalter, "Nachtbetrieb", lang, mehr=HILFE)
        else:
            hovercard.karte(schalter, "", HILFE, nur_mit_schalter=True)

    def zurueck():
        schalter.blockSignals(True)
        schalter.setChecked(False)
        schalter.blockSignals(False)
        schalter.update()

    nb.anzeige.connect(anzeige)
    nb.ausgeschaltet.connect(zurueck)
    schalter.toggled.connect(lambda an: nb.setze(an))
    fenster.kontext.job_ereignis.connect(nb.job_ereignis)
    if autostart:
        text = kern_nb.morgen_zusammenfassung()
        if text:
            kern_nb.protokoll(f"Morgen-Zusammenfassung gezeigt: {text}")
            QTimer.singleShot(1500, lambda: fenster.toasts.zeige(text, "fehler" if "\nFehler:" in text else "ok",
                                                                 dauer_ms=30000))
        if kern_nb.ist_an():                              # übersteht den Neustart
            schalter.blockSignals(True)
            schalter.setChecked(True)
            schalter.blockSignals(False)
            nb.setze(True, "nach Programmstart wieder aufgenommen")
            seit = str((kern_nb.zustand().get("nacht") or {}).get("seit") or "")[11:16]
            QTimer.singleShot(1800, lambda: fenster.toasts.zeige(
                f"Nachtbetrieb ist noch an{f' (seit {seit})' if seit else ''}: Wenn alles fertig ist, schaltet sich der Rechner aus.",
                "warn", knopf=("Ausschalten", lambda: schalter.setChecked(False)), dauer_ms=20000))
    return nb
