"""Stimmen (AU2): Zielstimmen verwalten, Stimmumwandlung (Seed-VC) und Sprechenlassen (Qwen3-TTS) in der Ton-Welt.

- ``Laeufer``: genau ein Stimmen-Lauf im Programm (GPU). Arbeit im Hintergrund-Thread, Fortschritt per Timer,
  Abbrechen beendet nur den eigenen Unterprozess.
- ``LaufLeiste``: Fortschrittsbalken + Text + Abbrechen, zeigt jeden laufenden Stimmen-Lauf an.
- ``StimmWahl``: Auswahl einer Zielstimme (nicht verwendbare Stimmen sind sichtbar, aber gesperrt – mit Grund).
- ``TonStimmen``: Seite „🎭 Stimmen“ mit Liste, Erfinden, Aufnahme einer Person (mit Einwilligung), Werkzeug-Pfaden.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QDate, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QFileDialog, QFrame, QHBoxLayout, QLineEdit,
                               QMessageBox, QProgressBar, QScrollArea, QSlider, QVBoxLayout, QWidget)

from app import protokoll
from app.hintergrund import Hintergrund
from app.theme import FARBEN, etikett_stil
from app.ui.bausteine import karte, knopf, label, mit_mikro, textfeld, zeile
from app.ui.panel_stil import Hinweiskarte
from app.ui.ton.dialoge import _Basis
from app.ui.ton.spieler import Spieler


def _st():
    from core.dienste import stimmen
    return stimmen


# ---------------------------------------------------------------------------------------------- Läufer
class Laeufer(QObject):
    """Ein Stimmen-Lauf zur Zeit (GPU). ``starte(titel, fn, **kw)`` ruft ``fn(..., lauf=Lauf)`` im Hintergrund."""

    gestartet = Signal(str)
    fortschritt = Signal(str, float)
    fertig = Signal(bool, object, str)          # ok, ergebnis bzw. Fehlertext, titel

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hg = Hintergrund(self)
        self.lauf = None
        self.titel = ""
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._takt)

    def laeuft(self) -> bool:
        return self.lauf is not None

    def starte(self, titel: str, fn, *args, nachher=None, **kw) -> bool:
        if self.lauf is not None:
            return False
        st = _st()
        self.lauf = st.Lauf()
        self.titel = titel
        lauf = self.lauf

        def fertig(ok, erg):
            self._timer.stop()
            self.lauf = None
            if not ok:
                erg = _klartext(str(erg))
            protokoll.log(f"Stimmen: {titel} – {'ok' if ok else erg}")
            if nachher:
                try:
                    nachher(ok, erg)
                except Exception as e:  # noqa: BLE001
                    protokoll.log(f"Stimmen: Nacharbeit fehlgeschlagen: {e}")
            self.fertig.emit(ok, erg, titel)
        self.gestartet.emit(titel)
        self.fortschritt.emit(f"{titel} …", 0.0)
        self._timer.start()
        self.hg.starte(fn, *args, lauf=lauf, fertig=fertig, **kw)
        return True

    def abbrechen(self):
        if self.lauf is not None:
            self.lauf.abbrechen()
            self.fortschritt.emit("Bricht ab …", self.lauf.anteil)

    def _takt(self):
        if self.lauf is not None:
            self.fortschritt.emit(self.lauf.text or f"{self.titel} …", self.lauf.anteil)


def _klartext(t: str) -> str:
    for p in ("WerkzeugFehlt: ", "GpuBelegt: ", "NichtErlaubt: ", "Abgebrochen: ", "ValueError: ", "RuntimeError: ",
              "PermissionError: ", "FileNotFoundError: "):
        t = t.replace(p, "")
    return t


def laeufer(fenster) -> Laeufer:
    """Der eine Läufer des Fensters (alle Ton-Seiten teilen ihn)."""
    l = getattr(fenster, "_stimm_laeufer", None)
    if l is None:
        l = Laeufer(fenster if isinstance(fenster, QObject) else None)
        try:
            fenster._stimm_laeufer = l
        except AttributeError:
            pass
    return l


class LaufLeiste(QFrame):
    """Fortschritt eines Stimmen-Laufs mit Abbrechen; unsichtbar, solange nichts läuft."""

    def __init__(self, fenster):
        super().__init__()
        self.l = laeufer(fenster)
        h = QVBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.text = label("", "klein", wort=True)
        self.balken = QProgressBar()
        self.balken.setRange(0, 1000)
        self.balken.setTextVisible(False)
        self.balken.setFixedHeight(12)
        self.b_ab = knopf("✕ Abbrechen", "leise", self.l.abbrechen,
                          tip=("Abbrechen", "Beendet nur die eigene Umwandlung bzw. Sprachausgabe."))
        h.addWidget(self.text)
        h.addWidget(zeile(self.balken, self.b_ab, strecken=0))
        self.l.fortschritt.connect(self._fort)
        self.l.fertig.connect(lambda *_: self.setVisible(False))
        self.l.gestartet.connect(lambda _t: self.setVisible(True))
        self.setVisible(self.l.laeuft())

    def _fort(self, text: str, anteil: float):
        self.setVisible(True)
        self.text.setText(text)
        self.balken.setValue(int(anteil * 1000))


class StimmWahl(QComboBox):
    """Zielstimmen des Projekts und der Werkstatt. Nicht verwendbare sind gesperrt (Grund im Tooltip).
    ``nur_synthetisch`` zeigt nur erfundene Stimmen (für das Sprechenlassen)."""

    def __init__(self, nur_synthetisch: bool = False):
        super().__init__()
        self.nur_synthetisch = nur_synthetisch
        self.setMinimumWidth(190)
        self.stimmen: list[dict] = []

    def neu(self, projekt: str | None, wahl: str | None = None):
        alt = wahl if wahl is not None else self.currentData()
        self.blockSignals(True)
        self.clear()
        try:
            self.stimmen = _st().stimmen_liste(projekt) if projekt else []
        except Exception:  # noqa: BLE001
            self.stimmen = []
        if self.nur_synthetisch:
            self.stimmen = [s for s in self.stimmen if s.get("art") == "synthetisch"]
        self.addItem("– Zielstimme wählen –", "")
        m = self.model()
        for s in self.stimmen:
            sym = "✨" if s.get("art") == "synthetisch" else "🎙️"
            ort = " (global)" if s.get("ort") == "global" else ""
            self.addItem(f"{sym} {s.get('name')}{ort}" + ("" if s["verwendbar"] else " – gesperrt"), s["ref"])
            i = self.count() - 1
            self.setItemData(i, s["grund"], Qt.ToolTipRole)
            if not s["verwendbar"] and isinstance(m, QStandardItemModel):
                m.item(i).setEnabled(False)
        i = self.findData(alt) if alt else -1
        if i > 0 and self.stimme_zu(alt) and self.stimme_zu(alt)["verwendbar"]:
            self.setCurrentIndex(i)
        else:
            self.setCurrentIndex(0)
        self.blockSignals(False)

    def stimme_zu(self, ref) -> dict | None:
        return next((s for s in self.stimmen if s["ref"] == ref), None)

    def gewaehlt(self) -> dict | None:
        s = self.stimme_zu(self.currentData())
        return s if s and s["verwendbar"] else None


class UmwandlungsRegler(QWidget):
    """Die drei Seed-VC-Regler mit deutschen Namen und Erklärung."""

    def __init__(self):
        super().__init__()
        g = QVBoxLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        self.s: dict[str, tuple[QSlider, object, float]] = {}
        for k, (name, lo, hi, std, schritt, einheit, hilfe) in _st().UMWANDLUNG_REGLER.items():
            wert = label("", "dim")
            sl = QSlider(Qt.Horizontal)
            sl.setObjectName("umw_" + k)
            sl.setRange(round(lo / schritt), round(hi / schritt))
            sl.setValue(round(std / schritt))
            sl.setToolTip(hilfe)
            n = label(name, "text")
            n.setToolTip(hilfe)
            self.s[k] = (sl, wert, schritt, einheit)
            sl.valueChanged.connect(lambda _v, k=k: self._text(k))
            g.addWidget(zeile(n, "|", wert))
            g.addWidget(sl)
            self._text(k)

    def _text(self, k):
        sl, wert, schritt, einheit = self.s[k]
        v = sl.value() * schritt
        if k == "tonhoehe_hs":
            t = f"{v:+.0f} Halbtöne" if v else "unverändert"
        elif k == "cfg_rate":
            t = f"{v:.2f}".replace(".", ",")
        else:
            t = f"{v:.0f} {einheit}"
        wert.setText(t)

    def werte(self) -> dict:
        return {k: round(sl.value() * schritt, 3) for k, (sl, _w, schritt, _e) in self.s.items()}

    def setze(self, k: str, v: float):
        sl, _w, schritt, _e = self.s[k]
        sl.setValue(round(float(v) / schritt))


# ---------------------------------------------------------------------------------------------- Dialoge
class EinwilligungFelder:
    """Felder „wer, wann, wofür“ + Häkchen; von Person- und Einwilligungsdialog genutzt."""

    def __init__(self, form, alt: dict | None = None):
        alt = alt or {}
        self.person = QLineEdit(alt.get("person", ""))
        self.person.setPlaceholderText("Wer hat eingewilligt? (Name oder Kürzel)")
        self.datum = QDateEdit()
        self.datum.setCalendarPopup(True)
        self.datum.setDisplayFormat("dd.MM.yyyy")
        q = QDate.fromString(alt.get("datum", ""), "yyyy-MM-dd")
        self.datum.setDate(q if q.isValid() else QDate.currentDate())
        self.zweck = QLineEdit(alt.get("zweck", "Zielstimme für die Stimmumwandlung im Spielprojekt"))
        self.zweck.setPlaceholderText("Wofür? z. B. „Stimme der Figur X im Spiel, auch kommerziell“")
        self.nachweis = QLineEdit(alt.get("nachweis", ""))
        self.nachweis.setPlaceholderText("Nachweis (optional), z. B. „schriftlich, Zettel vom …“")
        self.erteilt = QCheckBox("Die Person hat eingewilligt, dass ihre Stimme dafür verwendet und nachgebildet wird")
        self.erteilt.setChecked(alt.get("erteilt") is True)
        form.addRow("Wer", self.person)
        form.addRow("Wann", self.datum)
        form.addRow("Wofür", self.zweck)
        form.addRow("Nachweis", self.nachweis)
        form.addRow("", self.erteilt)

    def fehler(self) -> str:
        if not self.person.text().strip() or not self.zweck.text().strip():
            return "Wer und wofür sind Pflicht."
        if not self.erteilt.isChecked():
            return "Ohne Einwilligung der Person geht es nicht."
        return ""

    def daten(self) -> dict:
        out = {"person": self.person.text().strip(), "datum": self.datum.date().toString("yyyy-MM-dd"),
               "zweck": self.zweck.text().strip(), "erteilt": self.erteilt.isChecked()}
        if self.nachweis.text().strip():
            out["nachweis"] = self.nachweis.text().strip()
        return out


def _ort_combo(projekt: str | None) -> QComboBox:
    c = QComboBox()
    if projekt:
        c.addItem("nur dieses Projekt", "projekt")
    c.addItem("alle Projekte (Werkstatt)", "global")
    return c


class SynthDialog(_Basis):
    """Synthetische Stimme erfinden: Beschreibung → Qwen3-TTS VoiceDesign spricht einmal den Probetext."""

    def __init__(self, eltern, projekt: str | None):
        super().__init__(eltern, "Stimme erfinden")
        self.name = QLineEdit()
        self.name.setPlaceholderText("z. B. „Hafenarbeiter alt“")
        self.beschreibung = textfeld(hoehe=80, platzhalter="Wie soll die Stimme klingen? z. B. „rauer älterer "
                                                            "Hafenarbeiter, tiefe Stimme, langsam, etwas heiser“")
        self.probetext = QLineEdit()
        self.probetext.setPlaceholderText("Probetext (optional, mindestens ein, zwei Sätze)")
        self.sprache = QComboBox()
        self.sprache.addItems(["de", "en"])
        self.ort = _ort_combo(projekt)
        self.form.addRow("Name", self.name)
        self.form.addRow("Beschreibung", mit_mikro(self.beschreibung))
        self.form.addRow("Probetext", self.probetext)
        self.form.addRow("Sprache", self.sprache)
        self.form.addRow("Gilt für", self.ort)
        self.lay.addWidget(label("Qwen3-TTS erfindet die Stimme (keine echte Person – bitte niemanden nachbauen lassen). "
                                 "Das dauert etwa eine halbe Minute und braucht die Grafikkarte. Die Stimme wird als "
                                 "„synthetisch“ gekennzeichnet.", "klein", wort=True))
        self._knoepfe("✨ Erfinden")

    def _pruefen(self):
        if not self.name.text().strip() or not self.beschreibung.toPlainText().strip():
            self.melde("Name und Beschreibung sind Pflicht.")
            return
        self.accept()

    def daten(self) -> dict:
        return {"name": self.name.text().strip(), "beschreibung": self.beschreibung.toPlainText().strip(),
                "probetext": self.probetext.text().strip(), "sprache": self.sprache.currentText(),
                "ort": self.ort.currentData()}


class PersonDialog(_Basis):
    """Stimme einer Person: Datei wählen oder direkt aufnehmen (5–30 s) + Einwilligung (Pflicht)."""

    def __init__(self, eltern, projekt: str | None, aufnahme_fabrik=None):
        super().__init__(eltern, "Stimme einer Person")
        self.setMinimumWidth(620)
        self._fabrik = aufnahme_fabrik
        self._auf = None
        self._tmp = Path(tempfile.mkdtemp(prefix="knetomati_ref_"))
        self.datei: Path | None = None
        self.name = QLineEdit()
        self.name.setPlaceholderText("z. B. „Funkerin (Anna)“")
        self.l_datei = label("noch keine Aufnahme", "dim", wort=True)
        self.b_datei = knopf("📂 Datei …", klick=self._waehlen)
        self.b_auf = knopf("⏺ Aufnehmen", klick=self._aufnehmen,
                           tip=("Aufnehmen", "5–30 Sekunden ruhig und natürlich sprechen. Noch einmal klicken: Stopp."))
        self._uhr = QTimer(self)
        self._uhr.setInterval(250)
        self._uhr.timeout.connect(self._zeit)
        self.ort = _ort_combo(projekt)
        self.form.addRow("Name", self.name)
        self.form.addRow("Referenz", zeile(self.b_datei, self.b_auf, self.l_datei, strecken=None))
        self.form.addRow("Gilt für", self.ort)
        self.form.addRow(label("Einwilligung", "h3"))
        self.ein = EinwilligungFelder(self.form)
        self.lay.addWidget(label("Die Aufnahme bleibt in deiner Werkstatt bzw. im Projekt – nie im Programm-Repo. "
                                 "Ohne dokumentierte Einwilligung (wer, wann, wofür) wird nichts gespeichert. Die "
                                 "Beispielstimmen von Seed-VC sind tabu.", "klein", wort=True))
        self._knoepfe("Stimme speichern")

    def _waehlen(self):
        p, _ = QFileDialog.getOpenFileName(self, "Referenz der Stimme (5–30 s)", "", "Ton (*.wav *.flac *.ogg *.mp3 *.m4a)")
        if p:
            self._setze(Path(p))

    def _setze(self, p: Path):
        try:
            lg = _st()._laenge(p)
        except Exception:  # noqa: BLE001
            lg = 0.0
        self.datei = p
        hinweis = "" if 5 <= lg <= 30 else (" – zu kurz (mind. 5 s)" if lg < 5 else " – wird auf 30 s gekürzt")
        self.l_datei.setText(f"{p.name} · {lg:.1f} s{hinweis}".replace(".", ",", 1) if lg else p.name)

    def _aufnehmen(self):
        from core.dienste import ton
        if self._auf is None:
            if self._fabrik is None:
                ok, grund = ton.Aufnahme.verfuegbar()
                if not ok:
                    self.melde(f"Aufnahme geht nicht: {grund}")
                    return
            self._auf = ton.Aufnahme(strom_fabrik=self._fabrik)
            try:
                self._auf.start()
            except Exception as e:  # noqa: BLE001
                self._auf = None
                self.melde(f"Aufnahme geht nicht: {e}")
                return
            self._t0 = 0
            self.b_auf.setText("⏹ Stopp")
            self._uhr.start()
            return
        daten = self._auf.stop()
        self._auf = None
        self._uhr.stop()
        self.b_auf.setText("⏺ Neu aufnehmen")
        if daten is None or len(daten) < 48000:
            self.melde("Die Aufnahme war zu kurz.")
            return
        p = ton.wav_schreiben(self._tmp / "referenz_aufnahme.wav", daten)
        self._setze(p)

    def _zeit(self):
        self._t0 += 0.25
        self.l_datei.setText(f"⏺ nimmt auf … {self._t0:.0f} s".replace(".", ","))

    def _pruefen(self):
        if self._auf is not None:
            self._aufnehmen()
        if not self.name.text().strip():
            self.melde("Gib der Stimme einen Namen.")
            return
        if self.datei is None:
            self.melde("Wähl eine Datei oder nimm die Stimme auf.")
            return
        f = self.ein.fehler()
        if f:
            self.melde(f)
            return
        self.accept()

    def daten(self) -> dict:
        return {"name": self.name.text().strip(), "datei": str(self.datei), "ort": self.ort.currentData(),
                "einwilligung": self.ein.daten()}


class EinwilligungDialog(_Basis):
    def __init__(self, eltern, alt: dict | None):
        super().__init__(eltern, "Einwilligung")
        self.ein = EinwilligungFelder(self.form, alt)
        self.widerruf = QCheckBox("Einwilligung widerrufen (Stimme wird gesperrt)")
        self.widerruf.setChecked(bool((alt or {}).get("widerrufen")))
        self.form.addRow("", self.widerruf)
        self._knoepfe("Speichern")

    def _pruefen(self):
        f = self.ein.fehler()
        if f and not self.widerruf.isChecked():
            self.melde(f)
            return
        self.accept()

    def daten(self) -> dict:
        out = self.ein.daten()
        if self.widerruf.isChecked():
            out["widerrufen"] = QDate.currentDate().toString("yyyy-MM-dd")
        return out


class WerkzeugDialog(_Basis):
    """Pfade zu Seed-VC, Qwen3-TTS und deep-filter (leer = Standard in der Werkstatt)."""

    def __init__(self, eltern):
        super().__init__(eltern, "Werkzeuge für Stimmen")
        self.setMinimumWidth(720)
        st = _st()
        w = st.werkzeuge()
        konf = st._konfig()
        self.felder: dict[str, QLineEdit] = {}
        for k in st.WERKZEUG_ENV:
            e = QLineEdit(konf.get(k, ""))
            e.setPlaceholderText(w[k])
            self.felder[k] = e
            b = knopf("…", "leise", lambda _=False, k=k: self._waehlen(k))
            self.form.addRow(st.WERKZEUG_TEXT[k], zeile(e, b, strecken=0))
        status = st.werkzeug_status()
        for k, s in status.items():
            self.lay.addWidget(label(("✓ " if s["ok"] else "⚠ ") + f"{st.WERKZEUG_TEXT[k]}: {s['text']}",
                                     "klein", wort=True))
        self.lay.addWidget(label("Leer lassen = Standard (grau). Seed-VC und Qwen3-TTS laufen immer als eigene "
                                 "Programme mit eigener Python-Umgebung.", "klein", wort=True))
        self._knoepfe("Speichern")

    def _waehlen(self, k):
        if k == "deep_filter":
            p, _ = QFileDialog.getOpenFileName(self, "deep-filter", "")
        else:
            p = QFileDialog.getExistingDirectory(self, _st().WERKZEUG_TEXT[k])
        if p:
            self.felder[k].setText(p)

    def daten(self) -> dict:
        return {k: e.text().strip() for k, e in self.felder.items()}


# ---------------------------------------------------------------------------------------------- Seite
class StimmKarte(QFrame):
    def __init__(self, seite, s: dict):
        super().__init__()
        self.setProperty("rolle", "karte2")
        self.s = s
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 10, 14, 10)
        h.setSpacing(10)
        links = QVBoxLayout()
        links.setSpacing(3)
        synth = s.get("art") == "synthetisch"
        art = label("✨ synthetisch" if synth else "🎙️ Person")
        art.setStyleSheet(etikett_stil(FARBEN["violett"] if synth else FARBEN["cyan"]))
        ort = label("global" if s.get("ort") == "global" else "Projekt", "klein")
        name = label(s.get("name", s.get("id")), "h3")
        links.addWidget(zeile(name, art, ort, "|"))
        if s.get("beschreibung"):
            links.addWidget(label(s["beschreibung"], "text", wort=True))
        lg = s.get("referenz_laenge_s")
        zust = label(("✓ " if s["verwendbar"] else "⛔ ") + s["grund"]
                     + (f" · Referenz {lg:.1f} s".replace(".", ",") if lg else ""), "klein", wort=True)
        zust.setStyleSheet(f"color: {FARBEN['ok'] if s['verwendbar'] else FARBEN['bad']};")
        links.addWidget(zust)
        h.addLayout(links, 1)
        h.addWidget(knopf("▶", klick=lambda: seite.anhoeren(s), tip=("Anhören", "Die Referenz dieser Stimme.")),
                    0, Qt.AlignVCenter)
        if not synth:
            h.addWidget(knopf("🖊 Einwilligung …", klick=lambda: seite.einwilligung(s)), 0, Qt.AlignVCenter)
        h.addWidget(knopf("🗑", "leise", lambda: seite.loeschen(s), tip=("Löschen", "Stimme samt Referenz löschen.")),
                    0, Qt.AlignVCenter)


class TonStimmen(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.spieler = Spieler(self)
        self.aufnahme_fabrik = None            # Tests: Attrappe für den Personen-Dialog
        self.l = laeufer(fenster)
        self._baue()
        kontext.projekt_geaendert.connect(lambda _p: self.neu())
        self.l.fertig.connect(lambda *_: self.neu())
        self.neu()

    def _baue(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        self.titel = label("Stimmen", "h1")
        self.b_synth = knopf("✨ Stimme erfinden …", "primaer", self.erfinden,
                             tip=("Stimme erfinden", "Qwen3-TTS erfindet eine Stimme aus einer Beschreibung."))
        self.b_person = knopf("🎙️ Stimme einer Person …", klick=self.person,
                              tip=("Stimme einer Person", "Aufnahme (5–30 s) einer Person, die eingewilligt hat."))
        lay.addWidget(zeile(self.titel, "|", self.b_person, self.b_synth,
                            knopf("⚙ Werkzeuge …", "leise", self.werkzeuge)))
        lay.addWidget(label("Zielstimmen für die Stimmumwandlung: Du sprichst, und Seed-VC macht daraus die Klangfarbe "
                            "der Zielstimme – Betonung und Pausen bleiben deine. Synthetische Stimmen können Zeilen "
                            "auch ganz ohne Aufnahme sprechen.", "dim", wort=True))
        mitte = QHBoxLayout()
        mitte.setSpacing(12)
        lay.addLayout(mitte, 1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        innen = QWidget()
        self.spalte = QVBoxLayout(innen)
        self.spalte.setAlignment(Qt.AlignTop)
        self.spalte.setSpacing(8)
        sc.setWidget(innen)
        mitte.addWidget(sc, 3)
        rechts = QVBoxLayout()
        mitte.addLayout(rechts, 1)
        lk = karte()
        lk.layout().addWidget(label("Gerade", "h3"))
        self.leiste = LaufLeiste(self.fenster)
        lk.layout().addWidget(self.leiste)
        self.l_ruhe = label("Nichts in Arbeit.", "klein")
        lk.layout().addWidget(self.l_ruhe)
        self.l.gestartet.connect(lambda _t: self.l_ruhe.setVisible(False))
        self.l.fertig.connect(lambda *_: self.l_ruhe.setVisible(True))
        rechts.addWidget(lk)
        self.wk = karte()
        rechts.addWidget(self.wk)
        rk = karte()
        rk.layout().addWidget(label("Regeln", "h3"))
        for t in ("Stimmen echter Personen nur mit Einwilligung: wer, wann, wofür. Ohne Einwilligung gesperrt.",
                  "Synthetische Stimmen sind als „synthetisch“ gekennzeichnet und bilden keine echte Person nach.",
                  "Stimmaufnahmen bleiben in der Werkstatt bzw. im Projekt – nie im Programm-Repo.",
                  "Die GPU nutzt immer nur einer. Ist sie belegt, wartet der Lauf (abbrechbar)."):
            rk.layout().addWidget(label("• " + t, "klein", wort=True))
        rechts.addWidget(rk)
        rechts.addStretch(1)

    def meldungs_zeile(self):
        return self.titel.parentWidget(), self.titel.parentWidget().rect()

    def neu(self, *_):
        while self.spalte.count():
            w = self.spalte.takeAt(0).widget()
            if w:
                w.deleteLater()
        st = _st()
        k = self.kontext
        liste_ = st.stimmen_liste(k.projekt) if k.projekt else st.stimmen_liste(None)
        for s in liste_:
            self.spalte.addWidget(StimmKarte(self, s))
        if not liste_:
            h = Hinweiskarte("🎭", "Noch keine Zielstimmen",
                             "Lass eine Stimme erfinden (✨) – z. B. „rauer älterer Hafenarbeiter, tiefe Stimme“ – oder "
                             "nimm die Stimme einer Person auf, die eingewilligt hat (🎙️).")
            h.setMaximumWidth(720)
            self.spalte.addWidget(h)
        wl = self.wk.layout()
        while wl.count():
            it = wl.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        wl.addWidget(label("Werkzeuge", "h3"))
        for name, s in st.werkzeug_status().items():
            z = label(("✓ " if s["ok"] else "⚠ ") + f"{st.WERKZEUG_TEXT[name]}" + ("" if s["ok"] else f": {s['text']}"),
                      "klein", wort=True)
            z.setStyleSheet(f"color: {FARBEN['ok'] if s['ok'] else FARBEN['warn']};")
            wl.addWidget(z)
        ok = st.werkzeug_status()["qwentts"]["ok"]
        self.b_synth.setEnabled(ok)
        self.b_synth.setToolTip("" if ok else st.werkzeug_status()["qwentts"]["text"])

    def anhoeren(self, s: dict):
        if not self.spieler.verfuegbar:
            self.fenster.melde(self.spieler.grund or "Wiedergabe nicht verfügbar", "warn")
            return
        self.spieler.laden(s["referenz_pfad"])
        self.spieler.abspielen()

    def erfinden(self):
        dlg = SynthDialog(self, self.kontext.projekt)
        if not dlg.exec():
            return
        d_ = dlg.daten()
        st = _st()

        def nachher(ok, erg):
            if ok:
                self.fenster.melde(f"Stimme „{erg['name']}“ erfunden – hör sie dir mit ▶ an.", "ok")
            else:
                self.fenster.melde(f"Erfinden ging nicht: {erg}", "warn")
        if not self.l.starte(f"Stimme „{d_['name']}“ erfinden", st.stimme_synthetisch, self.kontext.projekt, d_["name"],
                             d_["beschreibung"], d_["probetext"], d_["ort"], d_["sprache"], nachher=nachher):
            self.fenster.melde("Es läuft schon etwas – erst warten oder abbrechen.", "info")

    def person(self):
        dlg = PersonDialog(self, self.kontext.projekt, self.aufnahme_fabrik)
        if not dlg.exec():
            return
        d_ = dlg.daten()
        try:
            s = _st().stimme_aus_datei(self.kontext.projekt, d_["datei"], d_["name"], d_["einwilligung"], d_["ort"])
        except Exception as e:  # noqa: BLE001
            self.fenster.melde(f"Ging nicht: {e}", "warn")
            return
        self.fenster.melde(f"Stimme „{s['name']}“ gespeichert" + (" (auf 30 s gekürzt)." if s.get("gekuerzt") else "."), "ok")
        self.neu()

    def einwilligung(self, s: dict):
        dlg = EinwilligungDialog(self, s.get("einwilligung"))
        if dlg.exec():
            try:
                _st().einwilligung_setzen(self.kontext.projekt, s["ref"], dlg.daten())
            except Exception as e:  # noqa: BLE001
                self.fenster.melde(f"Ging nicht: {e}", "warn")
            self.neu()

    def loeschen(self, s: dict):
        if QMessageBox.question(self, "Stimme löschen", f"„{s.get('name')}“ samt Referenz löschen? Fertige Versionen "
                                "bleiben, aber neue Umwandlungen mit dieser Stimme gehen nicht mehr.") != QMessageBox.Yes:
            return
        _st().stimme_loeschen(self.kontext.projekt, s["ref"])
        self.neu()

    def werkzeuge(self):
        dlg = WerkzeugDialog(self)
        if dlg.exec():
            _st().werkzeuge_setzen(**dlg.daten())
            self.neu()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.spieler.pause()
