"""Ton-Übersicht: alle Ton-Objekte des Projekts als Liste mit Art, Status, Länge, Lautheit, kleiner Wellenform und
Abspielknopf. Filter nach Art; oben „Ton-Auftrag“ und „Datei übernehmen“."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFileDialog, QFrame, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from app import kern, protokoll
from app.hintergrund import Hintergrund
from app.theme import etikett_stil, FARBEN
from app.ui import faul
from app.ui.bausteine import Segment, karte, knopf, label, zeile
from app.ui.panel_stil import Hinweiskarte
from app.ui.ton import ART_SYMBOL, status_farbe_text, zeit
from app.ui.ton.dialoge import AuftragDialog, DateiDialog, projekt_fehlt
from app.ui.ton.spieler import Spieler

FILTER = [(None, "Alle"), ("sfx", "💥 Geräusche"), ("stimme", "🗣️ Stimmen"), ("musik", "🎵 Musik"), ("ambiente", "🌲 Ambiente")]


class TonZeile(QFrame):
    def __init__(self, seite, e: dict, vd: Path | None):
        super().__init__()
        self.setProperty("rolle", "karte2")
        self.e = e
        l = zeile(abstand=12)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.addWidget(l)
        h = l.layout()
        sym = label(ART_SYMBOL.get(e["art"], "🔊"))
        sym.setStyleSheet("font-size: 26px;")
        sym.setFixedWidth(40)
        h.addWidget(sym)
        txt = QVBoxLayout()
        txt.setSpacing(2)
        t = label(e["name"], "fett")
        t.setStyleSheet("font-size: 16px; font-weight: 700;")
        txt.addWidget(t)
        unter = [f"{e['bereich']}", f"v{e['version']}" if e.get("version") else "noch keine Version"]
        if (e.get("varianten") or 0) > 1:
            unter.append(f"{e['varianten']} Varianten")
        if e.get("rolle"):
            unter.append(e["rolle"])
        txt.addWidget(label(" · ".join(unter), "klein"))
        h.addLayout(txt, 2)
        farbe, st = status_farbe_text(e.get("status"))
        chip = label(st)
        chip.setStyleSheet(etikett_stil(farbe))
        h.addWidget(chip)
        wf = QLabel()
        wf.setFixedSize(220, 44)
        if vd is not None and (vd / "vorschau" / "wellenform.png").is_file():
            wf.setPixmap(QPixmap(str(vd / "vorschau" / "wellenform.png")).scaled(220, 44, Qt.IgnoreAspectRatio,
                                                                               Qt.SmoothTransformation))
        h.addWidget(wf)
        kenn = label(f"{zeit(e.get('laenge_s'))}\n" + (f"{e['lufs']:.1f} LUFS".replace(".", ",") if e.get("lufs") is not None else "– LUFS"),
                     "dim")
        kenn.setFixedWidth(90)
        h.addWidget(kenn)
        self.b_spielen = knopf("▶", klick=lambda: seite.spielen(e, vd, self.b_spielen),
                               tip=("Anhören", "Spielt die neueste Version ab. Noch einmal klicken: anhalten."))
        self.b_spielen.setFixedWidth(46)
        self.b_spielen.setEnabled(vd is not None)
        h.addWidget(self.b_spielen)
        h.addWidget(knopf("Öffnen →", "primaer" if e.get("status") == "abnahme" else None,
                          klick=lambda: seite.fenster.ton_oeffnen(e["id"]),
                          tip=("Öffnen", "Wellenform, Schieberegler, Wünsche, Abnehmen.")))


class TonUebersicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.hg = Hintergrund(self)
        self.spieler = Spieler(self)
        self.spieler.laeuft_geaendert.connect(self._knopf_text)
        self._spielt: QWidget | None = None
        self._zeilen: list[TonZeile] = []
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(10)
        self.titel = label("Ton kneten", "h1")
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Suchen: „Tür“, „Funker“ …")
        self.suche.setFixedWidth(220)
        self.suche.textChanged.connect(self.neu)
        l.addWidget(zeile(self.titel, "|", self.suche,
                          knopf("⬆ Datei übernehmen …", klick=self.datei_holen,
                                tip=("Datei übernehmen", "WAV, OGG, MP3 oder FLAC als neues Ton-Objekt (v1). Ziehen ins Fenster geht auch.")),
                          knopf("🎲 Geräusch erzeugen", "primaer", self.erzeugen,
                                tip=("Geräusch erzeugen", "Beschreib das Geräusch – Stable Audio erzeugt es auf der "
                                     "Grafikkarte, gleich mit mehreren Varianten.")),
                          knopf("➕ Ton-Auftrag", None, self.auftrag_neu,
                                tip=("Ton-Auftrag", "Beschreib, was du brauchst – die KI bekommt es wie einen 3D-Auftrag."))))
        l.addWidget(label("Geräusche, Stimmen, Musik und Ambiente deines Projekts. ▶ hört rein, „Öffnen“ zeigt Wellenform, "
                          "Regler und Wünsche.", "dim", wort=True))
        self.filter = Segment([t for _k, t in FILTER])
        self.filter.geaendert.connect(lambda _i: self.neu())
        self.zaehler = label("", "dim")
        l.addWidget(zeile(self.filter, "|", self.zaehler))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        self.innen = QWidget()
        self.spalte = QVBoxLayout(self.innen)
        self.spalte.setAlignment(Qt.AlignTop)
        self.spalte.setSpacing(8)
        sc.setWidget(self.innen)
        l.addWidget(sc, 1)
        kontext.projekt_geaendert.connect(lambda _p: self.neu())
        kontext.daten_geaendert.connect(self.neu)
        if hasattr(kontext, "job_ereignis"):
            kontext.job_ereignis.connect(self._job)
        self.neu()

    def _job(self, e: dict):
        """Meldung, wenn „Geräusch erzeugen“ (AU3) fertig ist oder scheitert."""
        j = (e or {}).get("job") or {}
        if j.get("art") != "ton" or j.get("status") not in ("fertig", "fehler"):
            return
        if j.get("id") in getattr(self, "_gemeldet", set()):
            return
        self._gemeldet = getattr(self, "_gemeldet", set()) | {j.get("id")}
        d = j.get("daten") or {}
        if j["status"] == "fertig":
            n = len((j.get("ergebnis") or {}).get("versionen") or [])
            self.fenster.melde(f"🎲 „{d.get('name') or d.get('ton')}“: {n} Variante{'n' if n != 1 else ''} erzeugt – "
                               "zum Anhören öffnen.", "ok")
        else:
            self.fenster.melde(f"Geräusch erzeugen ging nicht: {j.get('meldung', '')}", "warn")

    def anzahl(self) -> int:
        return len(self._zeilen)

    def meldungs_zeile(self):
        return self.titel.parentWidget(), self.titel.parentWidget().rect()

    def neu(self, *_):
        if faul.aufschieben(self, self.neu):
            return
        while self.spalte.count():
            w = self.spalte.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._zeilen = []
        k = self.kontext
        art = FILTER[max(0, self.filter.index())][0]
        eintraege = kern.wert("ton.liste", k.projekt, art, standard=[]) if k.projekt else []
        such = self.suche.text().strip().lower()
        if such:
            eintraege = [e for e in eintraege if such in (e["name"] + " " + e.get("rolle", "") + " " + e["id"]).lower()]
        reihe = {"abnahme": 0, "zurueck": 1, "neu": 2, "text": 3}
        eintraege.sort(key=lambda e: (reihe.get(e.get("status"), 5), e["name"].lower()))
        auftraege = [a for a in (kern.wert("auftraege.liste", k.projekt, standard=[]) if k.projekt else [])
                     if a.get("ziel") == "ton" and a.get("status") in ("eingang", "freigegeben", "in_arbeit", "zurueck")]
        if auftraege:
            c = karte()
            c.layout().addWidget(label(f"📋 {len(auftraege)} offene Ton-Aufträge", "h3"))
            arten = {e["id"]: e["art"] for e in kern.wert("ton.liste", k.projekt, standard=[]) or []}
            for a in auftraege[:6]:
                tid = str(a.get("modell") or "")[4:]
                if arten.get(tid) in ("sfx", "ambiente") and a.get("status") != "in_arbeit":
                    c.layout().addWidget(zeile(label(f"• {a['titel']} – {a['status']}", "text"), "|",
                                               knopf("🎲 Erzeugen …", "leise", lambda _=False, a=a: self.erzeugen(a),
                                                     tip=("Erzeugen", "Das Geräusch dieses Auftrags mit Stable Audio "
                                                          "erzeugen."))))
                else:
                    c.layout().addWidget(label(f"• {a['titel']} – {a['status']}", "text"))
            self.spalte.addWidget(c)
        for e in eintraege:
            vd = kern.wert("ton.version_pfad", k.projekt, e["id"], standard=None) if e.get("version") else None
            z = TonZeile(self, e, vd)
            self._zeilen.append(z)
            self.spalte.addWidget(z)
        self.zaehler.setText(f"{len(eintraege)} Töne" if eintraege else "")
        if not eintraege:
            if not k.projekt:
                h = Hinweiskarte("📁", "Kein Projekt gewählt", "Wähl oben ein Projekt – Töne gehören immer zu einem Projekt.")
            else:
                h = Hinweiskarte("🔊", "Noch keine Töne" if not such else "Nichts gefunden",
                                 "Zieh eine Tondatei ins Fenster, sprich Texte unter „Aufnahme“ ein, lade Musik hoch – "
                                 "oder gib der KI einen Ton-Auftrag.", "🎙️ Zur Aufnahme",
                                 lambda: self.fenster.zeige("ton_aufnahme"))
            h.setMaximumWidth(720)
            self.spalte.addWidget(h)

    def showEvent(self, e):
        super().showEvent(e)
        faul.nachholen(self, self.neu)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.spieler.pause()

    # ---------- Abspielen
    def spielen(self, e: dict, vd: Path | None, b):
        if vd is None:
            return
        if not self.spieler.verfuegbar:
            self.fenster.melde(self.spieler.grund or "Wiedergabe nicht verfügbar", "warn")
            return
        if self._spielt is b and self.spieler.laeuft():
            self.spieler.pause()
            return
        self._spielt = b
        self.spieler.laden(vd / "ton.wav")
        self.spieler.abspielen()

    def _knopf_text(self, an: bool):
        for z in self._zeilen:
            z.b_spielen.setText("⏸" if an and z.b_spielen is self._spielt else "▶")

    # ---------- Anlegen
    def erzeugen(self, auftrag: dict | None = None):
        """🎲 Geräusch erzeugen: neues Ton-Objekt bzw. das Objekt eines Ton-Auftrags (AU3)."""
        from app.ui.ton.erzeugen import GeraeuschDialog, neu_erzeugen
        if projekt_fehlt(self.fenster):
            return
        a = auftrag or {}
        tid = str(a.get("modell") or "")[4:] or None
        dlg = GeraeuschDialog(self, "Geräusch erzeugen" + (f" – {a['titel']}" if a.get("titel") else ""),
                              beschreibung=a.get("beschreibung") or a.get("titel", ""), name=None if tid else "")
        if not dlg.exec():
            return
        neu_erzeugen(self.fenster, self.kontext, dlg.daten(), tid=tid, auftrag=a.get("id"))

    def auftrag_neu(self):
        if projekt_fehlt(self.fenster):
            return
        dlg = AuftragDialog(self, self.kontext)
        if not dlg.exec():
            return
        dd = dlg.daten()
        ok, a = kern.rufe("ton.auftrag_anlegen", self.kontext.projekt, dd["titel"], dd["art"], dd["beschreibung"],
                          **({"bezug": dd["bezug"]} if dd.get("bezug") else {}))
        if ok:
            protokoll.log(f"Ton-Auftrag {a['id']}")
            self.fenster.melde(f"Ton-Auftrag „{a['titel']}“ angelegt – steht im Chat für die KI.", "ok")
            self.kontext.aktualisieren()
        else:
            self.fenster.melde(f"Ging nicht: {a}", "fehler")

    def datei_holen(self):
        if projekt_fehlt(self.fenster):
            return
        pf, _ = QFileDialog.getOpenFileNames(self, "Tondatei wählen", str(Path.home()),
                                             "Ton (*.wav *.ogg *.mp3 *.flac *.opus);;Alle Dateien (*)")
        self.ablegen(pf)

    def ablegen(self, pfade: list):
        """Dateien (auch per Ziehen ins Fenster) als neue Ton-Objekte übernehmen – je Datei ein kurzer Dialog."""
        from core.dienste.ton import AUDIO_ENDUNGEN
        if projekt_fehlt(self.fenster):
            return
        for p in [x for x in pfade if Path(x).suffix.lower() in AUDIO_ENDUNGEN]:
            dlg = DateiDialog(self, p)
            if not dlg.exec():
                continue
            dd = dlg.daten()
            pid = self.kontext.projekt
            self.fenster.melde(f"Übernehme „{Path(p).name}“ …", "info")

            def fertig(ok, w, name=dd["name"]):
                if ok:
                    self.fenster.melde(f"„{name}“ ist da (v1).", "ok")
                    self.kontext.aktualisieren()
                else:
                    self.fenster.melde(f"Übernehmen ging nicht: {w}", "fehler")
            if dd["art"] == "musik":
                self.hg.starte(_musik, pid, p, dd, fertig=fertig)
            else:
                name, art = dd.pop("name"), dd.pop("art")
                self.hg.starte(_anlegen, pid, name, art, p, dd, fertig=fertig)


def _anlegen(pid, name, art, p, felder):
    from core.dienste import ton
    return ton.anlegen(pid, name, art, datei=p, **felder)


def _musik(pid, p, dd):
    from core.dienste import ton
    return ton.musik_hochladen(pid, p, dd["lizenz"], titel=dd["name"], gruppe=dd.get("gruppe", ""))
