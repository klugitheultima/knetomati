"""Musik: Stücke hochladen (Ziehen oder Wählen; WAV/OGG/MP3/FLAC) mit Pflichtfeld Lizenz bzw. Quelle, dazu Titel,
Stimmung, BPM und Gruppe (z. B. Menü/Spiel). Je Stück: anhören, Schleifenpunkte setzen. Pegel bleibt original."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLineEdit, QScrollArea,
                               QVBoxLayout, QWidget)

from app import kern, protokoll
from app.hintergrund import Hintergrund
from app.theme import FARBEN, etikett_stil
from app.ui.bausteine import Ablage, karte, knopf, label, zeile
from app.ui.panel_stil import Hinweiskarte
from app.ui.ton import zeit
from app.ui.ton.spieler import Spieler
from app.ui.ton.wellenform import Wellenform


def _ton():
    from core.dienste import ton
    return ton


class MusikKarte(QFrame):
    def __init__(self, seite, e: dict, vd: Path | None):
        super().__init__()
        self.setProperty("rolle", "karte2")
        self.e, self.vd, self.seite = e, vd, seite
        t = kern.wert("ton.lade", seite.kontext.projekt, e["id"], standard={}) or {}
        man = t.get("manifest") or {}
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 10, 14, 10)
        kopf = label(f"🎵 {t.get('titel') or e['name']}", "fett")
        kopf.setStyleSheet("font-size: 16px; font-weight: 700;")
        lic = _ton()._lizenz_text(t.get("lizenz"))
        chip = label(f"Lizenz: {lic}" if lic else "Lizenz fehlt!")
        chip.setStyleSheet(etikett_stil(FARBEN["ok"] if lic else FARBEN["bad"]))
        teile = [x for x in (t.get("stimmung"), f"{t['bpm']:g} BPM" if t.get("bpm") else "", t.get("gruppe"),
                             zeit((man.get("messung") or {}).get("laenge_s"))) if x]
        self.b_spielen = knopf("▶", klick=self._spielen, tip=("Anhören", "Mit Schleife: spielt den Schleifenbereich immer wieder."))
        l.addWidget(zeile(kopf, chip, label(" · ".join(teile), "dim"), "|", self.b_spielen,
                          knopf("Öffnen →", "leise", lambda: seite.fenster.ton_oeffnen(e["id"]))))
        self.welle = Wellenform(56, klein=True)
        if vd is not None and (vd / "ton.wav").is_file():
            h, lg = _ton().huellkurve(vd / "ton.wav", 600)
            self.welle.setze(h, lg)
        self.welle.geklickt.connect(lambda s: seite.spieler.springen(s))
        l.addWidget(self.welle)
        sch = t.get("schleife") or {}
        self.start = QDoubleSpinBox()
        self.ende = QDoubleSpinBox()
        for sp in (self.start, self.ende):
            sp.setDecimals(3)
            sp.setRange(0, max(1.0, self.welle.laenge))
            sp.setSuffix(" s")
            sp.setFixedWidth(110)
        self.start.setValue(sch.get("start_s") or 0.0)
        self.ende.setValue(sch.get("ende_s") or self.welle.laenge)
        self._zeige_schleife()
        self.start.valueChanged.connect(lambda _v: self._zeige_schleife())
        self.ende.valueChanged.connect(lambda _v: self._zeige_schleife())
        l.addWidget(zeile(label("Schleife", "dim"), self.start, label("bis", "dim"), self.ende,
                          knopf("⤓ Start = Position", "leise", lambda: self.start.setValue(seite.spieler.sekunden())),
                          knopf("⤓ Ende = Position", "leise", lambda: self.ende.setValue(seite.spieler.sekunden())),
                          "|", knopf("💾 Schleife speichern", klick=self._speichern)))

    def _zeige_schleife(self):
        self.welle.schleife = (self.start.value(), self.ende.value()) if self.ende.value() > self.start.value() else None
        self.welle.update()

    def _spielen(self):
        sp = self.seite.spieler
        if not sp.verfuegbar:
            self.seite.fenster.melde(sp.grund or "Wiedergabe nicht verfügbar", "warn")
            return
        if self.seite._karte is self and sp.laeuft():
            sp.pause()
            return
        self.seite._karte = self
        sp.schleife = True
        sp.bereich = self.welle.schleife
        sp.laden(self.vd / "ton.wav")
        sp.abspielen()

    def _speichern(self):
        s = _ton().schleife_normal({"start_s": self.start.value(), "ende_s": self.ende.value()})
        ok, w = kern.rufe("ton.felder_setzen", self.seite.kontext.projekt, self.e["id"], None, schleife=s)
        self.seite.fenster.melde(f"Schleife gespeichert: {zeit(s['start_s'])} bis {zeit(s['ende_s'])}" if ok else f"Ging nicht: {w}",
                                 "ok" if ok else "fehler")


class TonMusik(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.hg = Hintergrund(self)
        self.spieler = Spieler(self)
        self._karte = None
        self._karten: list[MusikKarte] = []
        self._datei: str | None = None
        self.spieler.position.connect(lambda s: self._karte.welle.position_setzen(s) if self._karte else None)
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(10)
        self.titel = label("Musik", "h1")
        l.addWidget(zeile(self.titel, "|"))
        l.addWidget(label("Eigene Stücke hochladen und je Projekt verwalten. Der Pegel bleibt original; die Lizenz bzw. "
                          "Quelle ist Pflicht.", "dim", wort=True))
        oben = QHBoxLayout()
        oben.setSpacing(12)
        l.addLayout(oben)
        self.ablage = Ablage("🎵 Musik hierher ziehen<br><span style='font-size:12px'>oder klicken zum Auswählen · WAV, OGG, MP3, FLAC</span>")
        self.ablage.setMinimumHeight(140)
        self.ablage.dateien.connect(lambda p: self.datei_waehlen(p[0]) if p else None)
        self.ablage.geklickt.connect(self._waehlen)
        oben.addWidget(self.ablage, 1)
        fk = karte()
        form = QFormLayout()
        self.l_datei = label("– noch keine Datei –", "dim")
        self.lizenz = QLineEdit()
        self.lizenz.setPlaceholderText("Pflicht: z. B. „eigene Komposition“, „CC-BY 4.0, Name, Link“")
        self.titel_feld = QLineEdit()
        self.stimmung = QLineEdit()
        self.stimmung.setPlaceholderText("z. B. ruhig, spannend, Hafen")
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(0, 300)
        self.bpm.setSpecialValueText("–")
        self.gruppe = QLineEdit()
        self.gruppe.setPlaceholderText("z. B. Menue oder Spiel (für den Spielpfad)")
        for t, w in (("Datei", self.l_datei), ("Lizenz / Quelle *", self.lizenz), ("Titel", self.titel_feld),
                     ("Stimmung", self.stimmung), ("BPM", self.bpm), ("Gruppe", self.gruppe)):
            form.addRow(t, w)
        fk.layout().addLayout(form)
        self.b_hoch = knopf("⬆ Hochladen", "primaer", self.hochladen)
        fk.layout().addWidget(zeile("|", self.b_hoch))
        fk.setMaximumWidth(760)
        oben.addWidget(fk, 2)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        innen = QWidget()
        self.spalte = QVBoxLayout(innen)
        self.spalte.setAlignment(Qt.AlignTop)
        self.spalte.setSpacing(8)
        sc.setWidget(innen)
        l.addWidget(sc, 1)
        kontext.projekt_geaendert.connect(lambda _p: self.neu())
        kontext.daten_geaendert.connect(self.neu)
        self.neu()

    def meldungs_zeile(self):
        return self.titel.parentWidget(), self.titel.parentWidget().rect()

    def neu(self, *_):
        self.spieler.stop()
        self._karte = None
        while self.spalte.count():
            w = self.spalte.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._karten = []
        k = self.kontext
        if not k.projekt:
            self.spalte.addWidget(Hinweiskarte("📁", "Kein Projekt gewählt", "Wähl oben ein Projekt."))
            return
        for e in kern.wert("ton.liste", k.projekt, "musik", standard=[]) or []:
            vd = kern.wert("ton.version_pfad", k.projekt, e["id"], standard=None) if e.get("version") else None
            c = MusikKarte(self, e, vd)
            self._karten.append(c)
            self.spalte.addWidget(c)
        if not self._karten:
            self.spalte.addWidget(label("Noch keine Musik in diesem Projekt.", "dim"))

    def _waehlen(self):
        p, _ = QFileDialog.getOpenFileName(self, "Musik wählen", str(Path.home()),
                                           "Ton (*.wav *.ogg *.mp3 *.flac);;Alle Dateien (*)")
        if p:
            self.datei_waehlen(p)

    def datei_waehlen(self, p: str):
        if Path(p).suffix.lower() not in _ton().AUDIO_ENDUNGEN:
            self.fenster.melde("Das ist keine Tondatei (WAV, OGG, MP3, FLAC).", "warn")
            return
        self._datei = p
        self.l_datei.setText(Path(p).name)
        if not self.titel_feld.text().strip():
            self.titel_feld.setText(Path(p).stem)
        self.lizenz.setFocus()

    def ablegen(self, pfade: list):
        if pfade:
            self.datei_waehlen(pfade[0])

    def hochladen(self):
        if not self.kontext.projekt:
            self.fenster.melde("Wähl oben zuerst ein Projekt.", "warn")
            return
        if not self._datei:
            self.fenster.melde("Zieh zuerst ein Stück in die Fläche oder klick sie an.", "info")
            return
        if not self.lizenz.text().strip():
            self.fenster.melde("Bei Musik ist Lizenz bzw. Quelle Pflicht.", "warn")
            self.lizenz.setFocus()
            return
        pid, datei = self.kontext.projekt, self._datei
        args = dict(lizenz=self.lizenz.text().strip(), titel=self.titel_feld.text().strip(), stimmung=self.stimmung.text().strip(),
                    bpm=self.bpm.value() or None, gruppe=self.gruppe.text().strip())
        self.b_hoch.setEnabled(False)

        def fertig(ok, erg):
            self.b_hoch.setEnabled(True)
            if not ok:
                self.fenster.melde(f"Hochladen ging nicht: {erg}", "fehler")
                return
            protokoll.log(f"Musik hochgeladen: {erg['id']}")
            self.fenster.melde(f"„{erg['name']}“ ist da.", "ok")
            self._datei = None
            self.l_datei.setText("– noch keine Datei –")
            for w in (self.titel_feld, self.stimmung):
                w.clear()
            self.bpm.setValue(0)
            self.kontext.aktualisieren()
        self.hg.starte(lambda: _ton().musik_hochladen(pid, datei, **args), fertig=fertig)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.spieler.pause()
