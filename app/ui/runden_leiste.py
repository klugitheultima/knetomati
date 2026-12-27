"""Bewertungsrunde (RU1): schmale Leiste in „Entscheiden“ und in der 3D-Ansicht.

„📋 Bewertungsrunde 3: 2 Rückgaben, 1 Abnahme · 4 Wünsche · endet in 4 min  [Runde fertig – an die KI]“

Sichtbar nur, solange eine Runde läuft (core/dienste/runden.py). Ein Zeitgeber prüft alle paar Sekunden den Stand
und schließt abgelaufene Runden ab (die Abschlussnachricht im Chat weckt die Modellbau-KI).

RS1: ``RundenFertigKarte`` – ist alles entschieden und die Runde noch offen, steht mitten im Bild (Entscheiden: statt der
Kacheln, 3D: statt der Bühne) ein großer Knopf „🏁 Fertig – an die KI geben“. ``PlanHinweis`` – kommt der Plan der KI zur
Runde, springt im Hauptfenster (über allen Ansichten) „📋 Plan zur Runde n wartet auf dich“ auf, mit [✓ passt, los],
[Plan ansehen], kurzem Ton und Countdown („startet sonst in 10 min von selbst“, core: ``runden.plan_status``).
"""
from __future__ import annotations

import weakref

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout

from app import kern
from app.theme import FARBEN, GROESSE
from app.ui.bausteine import knopf, label

TAKT_MS = 5000
_LEISTEN: "weakref.WeakSet" = weakref.WeakSet()    # alle Leisten und Fertig-Karten (Entscheiden, 3D): gemeinsam neu zeigen
_PLAN_HINWEISE: "weakref.WeakSet" = weakref.WeakSet()
FERTIG_TEXT = "Die KI liest alle Wünsche, schreibt dir einen Plan und legt los."


def alle_neu():
    """Alle Rundenleisten, Fertig-Karten und Plan-Hinweise neu zeigen (nach „Runde fertig“, „passt, los“)."""
    for l in list(_LEISTEN) + list(_PLAN_HINWEISE):
        try:
            l.aktualisieren()
        except RuntimeError:                       # Qt-Objekt schon weg
            pass


def runde_fertig(kontext) -> bool:
    """„Runde fertig – an die KI“ (kleine Leiste und großer Knopf): die offene Runde sofort abschließen."""
    p = getattr(kontext, "projekt", None)
    if not p:
        return False
    ok, m = kern.rufe("runden.abschliessen", p, "knopf")
    if ok and m:
        kontext.meldung.emit("Runde abgeschlossen – die KI liest jetzt alle Rückgaben zusammen und schreibt dir einen Plan.")
        try:
            kontext.chat_gesendet.emit({})
        except (AttributeError, RuntimeError, TypeError):
            pass
    elif not ok:
        kontext.meldung.emit(f"Runde nicht abgeschlossen: {m}")
    alle_neu()
    return bool(ok and m)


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
        runde_fertig(self.kontext)


# ---------------------------------------------------------------------------------------------- RS1: großer Fertig-Knopf
class RundenFertigKarte(QFrame):
    """„Alles entschieden – Runde n ist bereit“ mit großem Knopf „🏁 Fertig – an die KI geben“.

    Sichtbar (bzw. ``anzeigen(True, nr)``), wenn der Gastgeber ``setze_alles(True)`` gesagt hat und eine Runde offen
    ist. ``anzeigen``: eigene Anzeige-Funktion (3D: Seite im Bühnen-Stapel); Standard: ``setVisible``.
    ``zurueck``: optionaler kleiner Knopf „Modell wieder zeigen“ (3D)."""

    def __init__(self, kontext, anzeigen=None, zurueck=None):
        super().__init__()
        self.kontext = kontext
        self._anzeigen = anzeigen
        self._alles = False
        self.gezeigt = False
        self.runde: int | None = None
        self.setObjectName("runden_fertig_karte")
        self.setMaximumWidth(680)
        self.setMinimumWidth(340)
        self.setStyleSheet(f"QFrame#runden_fertig_karte {{ background: rgba(0, 229, 255, 26); border: 2px solid {FARBEN['cyan']}; "
                           f"border-radius: 18px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 28, 20)
        v.setSpacing(10)
        self.titel = label("Alles entschieden", None, wort=True)
        self.titel.setObjectName("runden_fertig_titel")
        self.titel.setStyleSheet(f"font-size: {GROESSE['h2']}px; font-weight: 800; color: #ffffff;")
        v.addWidget(self.titel)
        self.zusammen = label("", "dim", wort=True)
        self.zusammen.setObjectName("runden_fertig_zusammen")
        v.addWidget(self.zusammen)
        from app.ui.panel_stil import GrosserKnopf
        self.b_fertig = GrosserKnopf("🏁 Fertig – an die KI geben", "", "primaer", self.fertig)
        self.b_fertig.setObjectName("runden_fertig_gross")
        self.b_fertig.titel.setStyleSheet(f"font-size: {GROESSE['h2']}px; font-weight: 800; color: {FARBEN['auf_akzent']};")
        self.b_fertig.setMinimumHeight(64)
        self.b_fertig.setCursor(Qt.PointingHandCursor)
        v.addWidget(self.b_fertig)
        self.info = label(FERTIG_TEXT, None, wort=True)
        self.info.setObjectName("runden_fertig_info")
        self.info.setStyleSheet(f"font-size: {GROESSE['basis']}px; color: #ffffff;")
        v.addWidget(self.info)
        self.nebenbei = label("Ohne Klick endet die Runde nach 5 Minuten Pause von selbst.", "klein", wort=True)
        v.addWidget(self.nebenbei)
        self.b_zurueck = None
        if zurueck is not None:
            self.b_zurueck = knopf("Modell wieder zeigen", "werkzeug", zurueck,
                                   ("Modell wieder zeigen", "Blendet diese Karte aus. Die Runde bleibt offen – „Runde fertig“ "
                                                            "steht weiter oben in der schmalen Leiste."))
            self.b_zurueck.setObjectName("runden_fertig_zurueck")
            z = QHBoxLayout()
            z.addStretch(1)
            z.addWidget(self.b_zurueck)
            v.addLayout(z)
        _LEISTEN.add(self)
        self._timer = QTimer(self)
        self._timer.setInterval(TAKT_MS)
        self._timer.timeout.connect(self.aktualisieren)
        self._timer.start()
        kontext.projekt_geaendert.connect(lambda *_: self.aktualisieren())
        self._setzen(False)

    def setze_alles(self, alles: bool):
        self._alles = bool(alles)
        self.aktualisieren()

    def aktualisieren(self, *_):
        p = getattr(self.kontext, "projekt", None)
        st = (kern.wert("runden.stand", p, standard={}) or {}) if (p and self._alles) else {}
        soll = bool(self._alles and st.get("laeuft"))
        if soll:
            self.runde = st.get("runde")
            self.titel.setText(f"Alles entschieden – Runde {self.runde} ist bereit")
            z = f"In dieser Runde: {st.get('text') or 'noch kein Urteil'}"
            w = int(st.get("wuensche") or 0)
            if w:
                z += f" · {w} {'Wunsch' if w == 1 else 'Wünsche'}"
            self.zusammen.setText(z + ".")
        self._setzen(soll)

    def _setzen(self, soll: bool):
        self.gezeigt = soll
        if self._anzeigen is not None:
            self._anzeigen(soll, self.runde)
        else:
            self.setVisible(soll)

    def fertig(self):
        runde_fertig(self.kontext)


# ---------------------------------------------------------------------------------------------- RS1: Plan-Hinweis
TOENE: list[str] = []                     # (für Tests) gespielte Hinweistöne
_SOUND = None


def hinweis_ton(art: str = "plan") -> None:
    """Kurzer Hinweiston (zwei weiche Töne). Ohne Bildschirm (offscreen) nur gezählt; ohne QtMultimedia: Systemton."""
    TOENE.append(art)
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.platformName() in ("offscreen", "minimal"):
        return
    global _SOUND
    try:
        if _SOUND is None:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect
            _SOUND = QSoundEffect()
            _SOUND.setSource(QUrl.fromLocalFile(str(_ton_datei())))
            _SOUND.setVolume(0.6)
        _SOUND.play()
    except Exception:  # noqa: BLE001 – Ton ist Beiwerk
        from PySide6.QtWidgets import QApplication
        QApplication.beep()


def _ton_datei():
    """Zwei kurze Sinustöne (E5, A5) als WAV im Temp-Ordner – selbst erzeugt, nichts zu installieren."""
    import math
    import struct
    import tempfile
    import wave
    from pathlib import Path
    pfad = Path(tempfile.gettempdir()) / "knetomati_hinweis.wav"
    if pfad.is_file():
        return pfad
    rate, daten = 22050, bytearray()
    for freq, dauer in ((659.25, 0.12), (880.0, 0.22)):
        n = int(rate * dauer)
        for i in range(n):
            huelle = min(1.0, i / 300) * (1 - i / n) ** 1.5
            daten += struct.pack("<h", int(12000 * huelle * math.sin(2 * math.pi * freq * i / rate)))
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(daten))
    return pfad


def countdown_text(rest_s: float) -> str:
    """„startet sonst in 10 min von selbst“ (ab einer Minute in Minuten, darunter in Sekunden)."""
    rest = max(0, int(rest_s))
    if rest >= 60:
        return f"startet sonst in {max(1, round(rest / 60))} min von selbst"
    return f"startet sonst in {rest} s von selbst"


class PlanHinweis(QFrame):
    """Hauptfenster, über allen Ansichten: „📋 Plan zur Runde n wartet auf dich“ mit [✓ passt, los] und [Plan ansehen].

    Erscheint, solange der jüngste Plan des Projekts auf Timo wartet (``runden.plan_status``: wartet / rueckfrage);
    beim ersten Erscheinen eines Plans ein kurzer Ton. Läuft die Frist ab, schreibt der Hinweis die ⏱-Meldung
    (``runden.plan_ablauf_pruefen``) und verschwindet. „✕“ blendet ihn für diesen Plan aus."""

    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.st: dict = {}
        self._frist_t: float | None = None
        self._getont: set = set()
        self._weg: set = set()
        self.setObjectName("plan_hinweis")
        self.setStyleSheet(f"QFrame#plan_hinweis {{ background: rgba(255, 140, 40, 34); border: 2px solid {FARBEN['accent']}; "
                           f"border-radius: 12px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 8, 10, 8)
        h.setSpacing(12)
        tv = QVBoxLayout()
        tv.setSpacing(1)
        self.titel = label("", None, wort=True)
        self.titel.setObjectName("plan_hinweis_titel")
        self.titel.setStyleSheet(f"font-size: {GROESSE['gross']}px; font-weight: 800; color: #ffffff;")
        tv.addWidget(self.titel)
        self.countdown = label("", None, wort=True)
        self.countdown.setObjectName("plan_hinweis_countdown")
        self.countdown.setStyleSheet(f"font-size: {GROESSE['basis']}px; color: #ffffff;")
        tv.addWidget(self.countdown)
        h.addLayout(tv, 1)
        self.b_ok = knopf("✓ passt, los", "primaer", self.passt,
                          ("Plan bestätigen", "Sagt der KI: Der Plan passt, leg los. Ohne Rückmeldung startet sie 10 Minuten "
                                              "nach dem Plan von selbst."))
        self.b_ok.setObjectName("plan_hinweis_ok")
        h.addWidget(self.b_ok, 0, Qt.AlignVCenter)
        self.b_ansehen = knopf("Plan ansehen", None, self.ansehen,
                               ("Plan ansehen", "Öffnet den Chat an der Nachricht mit dem Plan. Dort kannst du auch antworten, "
                                                "wenn etwas nicht passt."))
        self.b_ansehen.setObjectName("plan_hinweis_ansehen")
        h.addWidget(self.b_ansehen, 0, Qt.AlignVCenter)
        self.b_weg = knopf("✕", "werkzeug", self.wegklicken,
                           ("Ausblenden", "Blendet den Hinweis für diesen Plan aus. Der Plan steht weiter im Chat; ohne "
                                          "Rückmeldung startet die KI nach Ablauf der Frist."))
        self.b_weg.setObjectName("plan_hinweis_weg")
        self.b_weg.setFixedWidth(34)
        h.addWidget(self.b_weg, 0, Qt.AlignVCenter)
        self.hide()
        _PLAN_HINWEISE.add(self)
        self._timer = QTimer(self)
        self._timer.setInterval(TAKT_MS)
        self._timer.timeout.connect(self.aktualisieren)
        self._timer.start()
        self._uhr = QTimer(self)
        self._uhr.setInterval(1000)
        self._uhr.timeout.connect(self._ticken)
        kontext.projekt_geaendert.connect(lambda *_: self.aktualisieren())
        try:
            kontext.chat_gesendet.connect(lambda *_: QTimer.singleShot(0, self.aktualisieren))
        except AttributeError:
            pass
        self.aktualisieren()

    def aktualisieren(self, *_):
        p = getattr(self.kontext, "projekt", None)
        st = {}
        if p:
            kern.wert("runden.plan_ablauf_pruefen", p, standard=[])      # Frist um: ⏱-Meldung (wer vorbeikommt)
            st = kern.wert("runden.plan_status", p, standard={}) or {}
        self.st = dict(st, projekt=p)
        zeigen = bool(st.get("plan") and st.get("status") in ("wartet", "rueckfrage") and st["plan"] not in self._weg)
        if not zeigen:
            self._frist_t = None
            self._uhr.stop()
            self.hide()
            return
        nr = st.get("runde")
        if st["status"] == "rueckfrage":
            self.titel.setText(f"📋 Plan zur Runde {nr} wartet auf dich – mit Rückfrage")
            self._frist_t = None
            self.countdown.setText("Die KI hat eine Frage zum Plan und wartet auf deine Antwort („Plan ansehen“ → ↩ Antworten).")
            self._uhr.stop()
        else:
            self.titel.setText(f"📋 Plan zur Runde {nr} wartet auf dich")
            self._frist_t = time.time() + int(st.get("rest_s") or 0)
            self._ticken()
            self._uhr.start()
        neu = st["plan"] not in self._getont
        self.show()
        if neu:
            self._getont.add(st["plan"])
            hinweis_ton("plan")

    def _ticken(self):
        if self._frist_t is None:
            return
        rest = self._frist_t - time.time()
        if rest <= 0:
            self._uhr.stop()
            self.aktualisieren()
            return
        self.countdown.setText(f"Sag der KI, ob er passt – sie {countdown_text(rest)}.")

    def _plan_nachricht(self) -> dict | None:
        p, mid = self.st.get("projekt"), self.st.get("plan")
        if not (p and mid):
            return None
        return next((m for m in kern.wert("chat.alle", p, standard=[]) or [] if m.get("id") == mid), None)

    def passt(self):
        m = self._plan_nachricht()
        if m is None:
            self.aktualisieren()
            return
        ok, w = kern.rufe("runden.plan_bestaetigen", self.st["projekt"], m)
        if ok:
            self.kontext.meldung.emit("✓ Plan bestätigt – die KI legt los.")
            try:
                self.kontext.chat_gesendet.emit({})
            except (AttributeError, RuntimeError, TypeError):
                pass
        else:
            self.kontext.meldung.emit(f"Plan nicht bestätigt: {w}")
        alle_neu()

    def ansehen(self):
        p, mid = self.st.get("projekt"), self.st.get("plan")
        f = self.fenster
        if not (p and mid) or not hasattr(f, "zeige"):
            return
        f.zeige("chat")
        seite = getattr(f, "seiten", {}).get("chat")
        if seite is not None and hasattr(seite, "zeige_nachricht"):
            seite.zeige_nachricht(p, mid)

    def wegklicken(self):
        if self.st.get("plan"):
            self._weg.add(self.st["plan"])
        self.aktualisieren()
