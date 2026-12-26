"""Ton-Detail: Wellenform mit Positionslinie, Wiedergabe mit Schleife und A/B gegen die Vorversion, Schieberegler
(ffmpeg-Filterkette, entprellt im Hintergrund), Wünsche im Zeitverlauf, Nachbessern / Abnehmen / Verwerfen."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QMessageBox, QPlainTextEdit, QScrollArea,
                               QSizePolicy, QSlider, QVBoxLayout, QWidget)

from app import kern, protokoll
from app.hintergrund import Hintergrund
from app.theme import FARBEN, etikett_stil
from app.ui.bausteine import Segment, karte, knopf, label, mit_mikro, zeile
from app.ui.panel_stil import Hinweiskarte, ampel_zeile
from app.ui.ton import ART_SYMBOL, status_farbe_text, zeit
from app.ui.ton.dialoge import FreigabeDialog
from app.ui.ton.spieler import Spieler
from app.ui.ton.stimmen import LaufLeiste, StimmWahl, UmwandlungsRegler, laeufer
from app.ui.ton.wellenform import Wellenform

ENTPRELLEN_MS = 300
PUNKTE = {"laenge": "Länge", "lautheit": "Lautheit", "spitze": "Spitze", "true_peak": "True Peak", "lizenz": "Lizenz",
          "freigabe": "Freigabe", "trocken": "Trocken geliefert", "zielstimme": "Zielstimme"}


def _ton():
    from core.dienste import ton
    return ton


class Regler(QWidget):
    """Ein Schieberegler mit Name und Wert (Doppelklick auf den Namen setzt ihn zurück)."""

    def __init__(self, schluessel: str, geaendert):
        super().__init__()
        t = _ton()
        self.k = schluessel
        self.name, self.lo, self.hi, self.std, self.schritt, self.einheit = t.REGLER[schluessel]
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(8)
        self.l_name = label(self.name, "text")
        self.l_wert = label("", "dim")
        self.l_wert.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.l_wert.setMinimumWidth(92)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(round(self.lo / self.schritt), round(self.hi / self.schritt))
        self.s.setValue(round(self.std / self.schritt))
        self.s.setObjectName("regler_" + schluessel)
        self.s.valueChanged.connect(lambda _v: (self._text(), geaendert()))
        self.l_name.mouseDoubleClickEvent = lambda _e: self.setze(self.std)
        g.addWidget(self.l_name, 0, 0)
        g.addWidget(self.l_wert, 0, 1)
        g.addWidget(self.s, 1, 0, 1, 2)
        self._text()

    def wert(self) -> float:
        return round(self.s.value() * self.schritt, 4)

    def setze(self, v: float, still: bool = False):
        if still:
            self.s.blockSignals(True)
        self.s.setValue(round(float(v) / self.schritt))
        self.s.blockSignals(False)
        self._text()

    def _text(self):
        v = self.wert()
        if self.einheit == "×":
            t = f"{v:.2f}×"
        elif self.einheit in ("dB", "Halbtöne"):
            t = f"{v:+.1f} {self.einheit}"
        elif self.einheit == "%":
            t = f"{v:.0f} %"
        else:
            t = f"{v:.2f} s"
        self.l_wert.setText(t.replace(".", ","))
        an = abs(v - self.std) > 1e-9
        self.l_name.setStyleSheet(f"color: {FARBEN['accent2']}; font-weight: 700;" if an else "")


class TonDetail(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.tid: str | None = None
        self.version: int | None = None
        self.t: dict = {}
        self.man: dict = {}
        self.hg = Hintergrund(self)
        self.spieler = Spieler(self)
        self._tmp = Path(tempfile.mkdtemp(prefix="knetomati_ton_"))
        self._lauf = 0
        self._vorschau: Path | None = None
        self._entprellen = QTimer(self)
        self._entprellen.setSingleShot(True)
        self._entprellen.setInterval(ENTPRELLEN_MS)
        self._entprellen.timeout.connect(self._vorschau_rechnen)
        self._baue()
        self.spieler.position.connect(self._pos)
        self.spieler.laeuft_geaendert.connect(lambda an: self.b_spielen.setText("⏸ Pause" if an else "▶ Abspielen"))
        kontext.projekt_geaendert.connect(lambda _p: self.oeffnen(None))
        if hasattr(kontext, "job_ereignis"):
            kontext.job_ereignis.connect(self._job)
        self.oeffnen(None)

    # ---------- Aufbau
    def _baue(self):
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(10)
        self.titel = label("Ton", "h1")
        self.chip_art = label("")
        self.chip_status = label("")
        self.v_combo = QComboBox()
        self.v_combo.setToolTip("Version (bei Geräuschen mit Varianten: „v… · Variante …“)")
        self.v_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.v_combo.activated.connect(lambda _i: self.oeffnen(self.tid, self.v_combo.currentData()))
        self.b_erzeugen = knopf("🎲 Neu erzeugen …", klick=self.erzeugen,
                                tip=("Neu erzeugen", "Diese Variante noch einmal mit Stable Audio erzeugen (Prompt, Dauer "
                                     "und Seed änderbar). Ergebnis: neue Version derselben Variante."))
        self.b_variante = knopf("➕ Variante anlegen", klick=self.variante_anlegen,
                                tip=("Variante anlegen", "Noch eine Variante dieses Geräuschs (nächste Nummer {nr} im "
                                     "Spielpfad) – erzeugt mit denselben Einstellungen und neuem Seed, bei Dateien aus "
                                     "einer weiteren Datei."))
        self.kopf = zeile(knopf("← Übersicht", "leise", lambda: self.fenster.zeige("ton_uebersicht")), self.titel,
                          self.chip_art, self.chip_status, "|", self.b_erzeugen, self.b_variante, label("Version", "dim"),
                          self.v_combo)
        l.addWidget(self.kopf)
        self.leer = Hinweiskarte("🔊", "Kein Ton gewählt", "Öffne einen Ton in der Übersicht – oder sprich unter „Aufnahme“ etwas ein.",
                                 "🔊 Zur Übersicht", lambda: self.fenster.zeige("ton_uebersicht"))
        self.leer.setMaximumWidth(720)
        l.addWidget(self.leer)
        self.inhalt = QWidget()
        il = QVBoxLayout(self.inhalt)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(10)
        l.addWidget(self.inhalt, 1)
        self.welle = Wellenform(180)
        self.welle.geklickt.connect(self._stelle)
        il.addWidget(self.welle)
        self.b_spielen = knopf("▶ Abspielen", "primaer", self._umschalten, tip=("Abspielen", "Leertaste geht auch."))
        self.b_schleife = knopf("🔁 Schleife", checkbar=True, klick=self._schleife,
                                tip=("Schleife", "Spielt immer wieder – gut, um Regler im Lauf zu hören."))
        self.ab = Segment(["A: aktuell", "B: vorher"],
                          tips=["Mit deinen Reglern (Vorhören)", "Die vorige Version zum Vergleich – an derselben Stelle"])
        self.ab.geaendert.connect(lambda _i: self._quelle_laden(behalten=True))
        self.l_pos = label("0,0 / 0,0 s", "dim")
        self.l_rechnet = label("", "warn")
        il.addWidget(zeile(self.b_spielen, knopf("⏹", klick=self._stopp), self.b_schleife, 12, self.ab, 12, self.l_pos,
                           self.l_rechnet, "|"))
        unten = QHBoxLayout()
        unten.setSpacing(12)
        il.addLayout(unten, 1)
        # Regler links
        rk = karte()
        rk.layout().addWidget(label("Schieberegler", "h3"))
        self.hinweis_trocken = label("", "klein", wort=True)
        rk.layout().addWidget(self.hinweis_trocken)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        rw = QWidget()
        rg = QGridLayout(rw)
        rg.setContentsMargins(0, 0, 6, 0)
        rg.setHorizontalSpacing(18)
        rg.setVerticalSpacing(10)
        self.regler: dict[str, Regler] = {}
        for i, k in enumerate(_ton().REGLER):
            r = Regler(k, self._geaendert)
            self.regler[k] = r
            rg.addWidget(r, i // 2, i % 2)
        sc.setWidget(rw)
        rk.layout().addWidget(sc, 1)
        self.b_zurueck = knopf("↺ Zurücksetzen", klick=self.zuruecksetzen, tip=("Zurücksetzen", "Alle Regler auf Standard."))
        self.b_speichern = knopf("💾 Als neue Version speichern", "primaer", self.speichern,
                                 tip=("Als neue Version speichern", "Rechnet die Regler fest ein (bei Stimmen ohne Funk/Hall) und "
                                      "legt eine neue Version zur Abnahme an. Die Regler-Stellungen stehen im Manifest."))
        rk.layout().addWidget(zeile(self.b_zurueck, "|", self.b_speichern))
        unten.addWidget(rk, 5)
        # Rechts: Kennzahlen, Wünsche, Entscheidung
        rechts = QScrollArea()
        rechts.setWidgetResizable(True)
        rechts.setFrameShape(QFrame.NoFrame)
        rechts.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rechts.setMinimumWidth(380)
        rinnen = QWidget()
        rinnen.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)     # folgt der Breite, kein Abschneiden
        self.rspalte = QVBoxLayout(rinnen)
        self.rspalte.setContentsMargins(0, 0, 6, 0)
        self.rspalte.setAlignment(Qt.AlignTop)
        rechts.setWidget(rinnen)
        unten.addWidget(rechts, 4)
        self.k_mess = karte()
        self._baue_umwandeln()
        wk = karte()
        wk.layout().addWidget(label("Wünsche", "h3"))
        self.l_stelle = label("Klick in die Wellenform, um eine Stelle zu markieren – oder schreib einen allgemeinen Wunsch.",
                              "klein", wort=True)
        wk.layout().addWidget(self.l_stelle)
        self.wunsch_text = QPlainTextEdit()
        self.wunsch_text.setPlaceholderText("z. B. „hier zu laut“, „Knarzen länger“ …")
        self.wunsch_text.setFixedHeight(64)
        wk.layout().addWidget(mit_mikro(self.wunsch_text))
        self.b_stelle_weg = knopf("📍 lösen", "leise", lambda: self._stelle(None),
                                  tip=("Stelle lösen", "Der Wunsch gilt dann fürs ganze Stück."))
        wk.layout().addWidget(zeile(self.b_stelle_weg, "|", knopf("➕ Wunsch hinzufügen", klick=self.wunsch_hinzufuegen)))
        self.wliste = QVBoxLayout()
        wk.layout().addLayout(self.wliste)
        self.rspalte.addWidget(wk)
        ek = karte()
        ek.layout().addWidget(label("Entscheiden", "h3"))
        self.b_nach = knopf("🔁 Nachbessern", klick=self.nachbessern,
                            tip=("Nachbessern", "Schickt die Wünsche an die KI (Chat + Auftrag), wie beim 3D-Modell."))
        self.b_ab = knopf("✅ Abnehmen", "primaer", self.abnehmen,
                          tip=("Abnehmen", "Passt so: Lieferpaket nach dem Projektprofil bauen."))
        self.b_weg = knopf("🗑 Verwerfen", "gefahr", self.verwerfen, tip=("Verwerfen", "Diese Version taugt nicht."))
        ek.layout().addWidget(zeile(self.b_nach, self.b_weg, "|", self.b_ab))
        self.b_freigabe = knopf("🖊 Freigabe der Stimme …", klick=self.freigabe,
                                tip=("Freigabe", "Wer spricht, und ist die Person mit Verwendung und Umwandlung einverstanden? "
                                     "Ohne Freigabe keine Lieferung."))
        ek.layout().addWidget(self.b_freigabe)
        self.rspalte.addWidget(ek)
        self.rspalte.addWidget(self.k_mess)
        self.k_info = karte()
        self.rspalte.addWidget(self.k_info)

    def _baue_umwandeln(self):
        """AU2: Karte „Stimme umwandeln“ (Seed-VC) und „Sprechen lassen“ (Qwen3-TTS) – nur bei Stimmen."""
        self.k_umw = karte()
        ul = self.k_umw.layout()
        ul.addWidget(label("🎭 Stimme umwandeln", "h3"))
        self.l_umw = label("Deine Aufnahme bekommt die Klangfarbe einer Zielstimme. Betonung und Pausen bleiben, "
                           "das Ergebnis wird eine neue Version – mit „B: vorher“ hörst du das Original.", "klein", wort=True)
        ul.addWidget(self.l_umw)
        self.stimm_wahl = StimmWahl()
        ul.addWidget(zeile(label("Zielstimme", "dim"), self.stimm_wahl, "|",
                           knopf("🎭 Stimmen …", "leise", lambda: self.fenster.zeige("ton_stimmen"))))
        self.umw_regler = UmwandlungsRegler()
        ul.addWidget(self.umw_regler)
        self.b_umw = knopf("🎭 Umwandeln", "primaer", self.umwandeln,
                           tip=("Umwandeln", "Seed-VC rechnet im Hintergrund (eigener Prozess, Grafikkarte). "
                                "Ist die GPU belegt, wartet es – Abbrechen geht jederzeit."))
        self.b_tts = knopf("🤖 Text sprechen lassen", klick=self.sprechen_lassen,
                           tip=("Sprechen lassen", "Qwen3-TTS spricht den Text dieser Zeile mit einer synthetischen "
                                "Stimme – ohne Aufnahme. Ergebnis: neue Version mit Herkunft „tts“."))
        ul.addWidget(zeile(self.b_tts, "|", self.b_umw))
        self.umw_leiste = LaufLeiste(self.fenster)
        ul.addWidget(self.umw_leiste)
        self.l_umw_fehlt = label("", "warn", wort=True)
        ul.addWidget(self.l_umw_fehlt)
        self.stimm_wahl.currentIndexChanged.connect(lambda _i: self._umw_knoepfe())
        laeufer(self.fenster).gestartet.connect(lambda _t: self._umw_knoepfe())
        laeufer(self.fenster).fertig.connect(lambda *_: self._umw_knoepfe())
        self.rspalte.addWidget(self.k_umw)

    def _umw_zeigen(self):
        ist_stimme = bool(self.tid) and self.t.get("art") == "stimme"
        self.k_umw.setVisible(ist_stimme)
        if not ist_stimme:
            return
        from core.dienste import stimmen
        self.stimm_wahl.neu(self.kontext.projekt, self.t.get("zielstimme") or None)
        ws = stimmen.werkzeug_status()
        fehlt = [w["text"] for k, w in ws.items() if k in ("seedvc", "qwentts") and not w["ok"]]
        self.l_umw_fehlt.setText(" ".join(fehlt))
        self.l_umw_fehlt.setVisible(bool(fehlt))
        self._umw_knoepfe()

    def _umw_knoepfe(self):
        if not hasattr(self, "b_umw"):
            return
        from core.dienste import stimmen
        ws = stimmen.werkzeug_status()
        frei = not laeufer(self.fenster).laeuft()
        s = self.stimm_wahl.gewaehlt()
        hat = bool(self.tid and self.t.get("versionen"))
        self.b_umw.setEnabled(frei and hat and s is not None and ws["seedvc"]["ok"])
        self.b_tts.setEnabled(frei and bool(self.tid) and bool(self.t.get("text")) and s is not None
                              and s.get("art") == "synthetisch" and ws["qwentts"]["ok"])

    def umwandeln(self):
        s = self.stimm_wahl.gewaehlt()
        if not self.tid or s is None:
            self.fenster.melde("Wähl erst eine Zielstimme.", "info")
            return
        from core.dienste import stimmen
        pid, tid, v, w = self.kontext.projekt, self.tid, self.version, self.umw_regler.werte()

        def nachher(ok, erg):
            if not ok:
                self.fenster.melde(f"Umwandeln ging nicht: {erg}", "warn")
                return
            self.fenster.melde(f"v{erg['version']} klingt jetzt nach „{s['name']}“. Vergleich mit „B: vorher“.", "ok")
            self.kontext.aktualisieren()
            if self.tid == tid:
                self.oeffnen(tid, erg["version"])
        if not laeufer(self.fenster).starte(f"Umwandeln auf „{s['name']}“", stimmen.umwandeln, pid, tid, s["ref"], v,
                                            w["diffusion_steps"], w["cfg_rate"], w["tonhoehe_hs"], nachher=nachher):
            self.fenster.melde("Es läuft schon eine Umwandlung – erst warten oder abbrechen.", "info")

    def sprechen_lassen(self):
        s = self.stimm_wahl.gewaehlt()
        if not self.tid or s is None or s.get("art") != "synthetisch":
            self.fenster.melde("Wähl eine synthetische Stimme (✨).", "info")
            return
        from core.dienste import stimmen
        pid, tid = self.kontext.projekt, self.tid

        def nachher(ok, erg):
            if not ok:
                self.fenster.melde(f"Sprechen ging nicht: {erg}", "warn")
                return
            self.fenster.melde(f"v{erg['version']} gesprochen von „{s['name']}“.", "ok")
            self.kontext.aktualisieren()
            if self.tid == tid:
                self.oeffnen(tid, erg["version"])
        if not laeufer(self.fenster).starte(f"„{s['name']}“ spricht", stimmen.sprechen, pid, s["ref"], None, tid,
                                            nachher=nachher):
            self.fenster.melde("Es läuft schon etwas – erst warten oder abbrechen.", "info")

    def meldungs_zeile(self):
        return self.kopf, self.kopf.rect()

    # ---------- Laden
    def zum_modell(self, bz: dict) -> bool:
        """AU4: zum 3D-Modell aus ``bezug`` wechseln und den Clip vorwählen."""
        f = self.fenster
        if not bz.get("modell") or not hasattr(f, "seiten"):
            return False
        self.spieler.stop()
        self.kontext.waehle(bz.get("bereich", ""), bz["modell"], None)
        f.zeige("ansicht")
        s = f.seiten.get("ansicht")
        if s is not None and bz.get("clip") and hasattr(s, "clipleiste"):
            s.clipleiste.waehle(bz["clip"])
            s.ton_knoepfe.aktualisieren()
        return True

    def oeffnen(self, tid: str | None, version: int | None = None):
        self.spieler.stop()
        self._entprellen.stop()
        self._lauf += 1
        self.welle.stelle = None
        t = _ton()
        k = self.kontext
        self.tid = None
        if tid and k.projekt:
            ok, td = kern.rufe("ton.lade", k.projekt, tid)
            if ok:
                self.tid, self.t = td["id"], td
        has = bool(self.tid and self.t.get("versionen"))
        self.leer.setVisible(not self.tid)
        self.inhalt.setVisible(bool(self.tid))
        self._umw_zeigen()
        for w in (self.chip_art, self.chip_status, self.v_combo):
            w.setVisible(bool(self.tid))
        self._erzeugen_knoepfe()
        if not self.tid:
            self.titel.setText("Ton")
            self.welle.setze(None, 0)
            return
        vs = self.t.get("versionen") or []
        if not vs:                                  # AU2: nur Text (z. B. zum Sprechenlassen) – keine Wellenform
            self.version = None
            self.v_combo.clear()
            self.titel.setText(self.t.get("name", self.tid))
            self.man = {}
            self.chip_art.setText(f"{ART_SYMBOL.get(self.t.get('art'), '')} {t.ART_TEXT.get(self.t.get('art'), '')}")
            farbe, st = status_farbe_text(self.t.get("status"))
            self.chip_status.setText(st)
            self.chip_status.setStyleSheet(etikett_stil(farbe))
            for b in (self.b_spielen, self.b_schleife, self.b_speichern, self.b_nach, self.b_ab, self.b_weg):
                b.setEnabled(False)
            self.b_freigabe.setVisible(self.t.get("art") == "stimme")
            self.welle.setze(None, 0)
            self._rechts()
            self._umw_knoepfe()
            return
        self.version = version if version in vs else (vs[-1] if vs else None)
        self.v_combo.clear()
        nr_von = self._varianten_je_version()
        for n in reversed(vs):
            self.v_combo.addItem(f"v{n} · Variante {nr_von[n]}" if len(set(nr_von.values())) > 1 else f"v{n}", n)
        self.v_combo.setCurrentIndex(max(0, self.v_combo.findData(self.version)))
        self.titel.setText(self.t.get("name", self.tid))
        art = self.t.get("art", "sfx")
        self.chip_art.setText(f"{ART_SYMBOL.get(art, '')} {t.ART_TEXT.get(art, art)}")
        self.chip_art.setStyleSheet(etikett_stil(FARBEN["cyan"]))
        self.man = t.manifest_lesen(self._vd()) if has else {}
        farbe, st = status_farbe_text(self.man.get("status") or self.t.get("status"))
        self.chip_status.setText(st)
        self.chip_status.setStyleSheet(etikett_stil(farbe))
        trocken = t.NUR_VORSCHAU.get(art, ())
        self.hinweis_trocken.setText("Funk-Filter und Hall wirken bei Stimmen nur beim Vorhören – geliefert wird trocken "
                                     "(den Funk macht das Spiel)." if trocken else
                                     "Die Regler wirken sofort hörbar (kurz rechnen). Gespeichert wird erst mit „Als neue Version speichern“.")
        self.zuruecksetzen(still=True)          # Basis ist die fertige Datei der Version: Regler starten bei Standard
        self._umw_knoepfe()
        self.ab.setze(0)
        self.ab.knoepfe[1].setEnabled(self._vorversion() is not None)
        for b in (self.b_spielen, self.b_schleife, self.b_speichern, self.b_nach, self.b_ab, self.b_weg):
            b.setEnabled(has)
        self.b_freigabe.setVisible(art == "stimme")
        self._welle_laden()
        self._quelle_laden()
        self._rechts()

    # ---------- Erzeugen und Varianten (AU3)
    def _varianten_je_version(self) -> dict:
        if not self.tid:
            return {}
        from core.dienste import geraeusche
        try:
            return {n: nr for nr, vs in geraeusche.varianten(self.kontext.projekt, self.tid).items() for n in vs}
        except FileNotFoundError:
            return {}

    def _erzeugen_knoepfe(self):
        ok = bool(self.tid) and self.t.get("art") in ("sfx", "ambiente")
        self.b_erzeugen.setVisible(ok)
        self.b_variante.setVisible(ok)
        if ok:
            hat = bool(self.t.get("versionen"))
            self.b_erzeugen.setText("🎲 Neu erzeugen …" if hat else "🎲 Erzeugen …")
            self.b_variante.setEnabled(hat)

    def erzeugen(self):
        """Leeres Objekt: Varianten 1 … n erzeugen. Sonst: die gezeigte Variante neu erzeugen (neue Version, Basis = gezeigte)."""
        if not self.tid:
            return
        from app.ui.ton.erzeugen import GeraeuschDialog, einreihen
        from core.dienste import geraeusche
        pid, tid = self.kontext.projekt, self.tid
        e = geraeusche.letzte_erzeugung(pid, tid) or {}
        hat = bool(self.t.get("versionen"))
        nr = int((self.man or {}).get("variante") or 1)
        dlg = GeraeuschDialog(self, f"Variante {nr} neu erzeugen" if hat else "Geräusch erzeugen",
                              beschreibung=e.get("beschreibung") or self.t.get("beschreibung", ""), prompt=e.get("prompt", ""),
                              name=None, dauer_s=e.get("dauer_s"), varianten=1 if hat else None, varianten_fest=hat,
                              hinweis=(f"Ergebnis: neue Version von Variante {nr}; mit „B: vorher“ hörst du die alte."
                                       if hat else ""))
        if not dlg.exec():
            return
        dd = dlg.daten()
        kw = {"varianten_nr": [nr], "basis": self.version} if hat else {"varianten": dd["varianten"]}
        einreihen(self.fenster, self.kontext, tid, dd["prompt"], self.t.get("name", ""), dauer_s=dd["dauer_s"],
                  seed=dd["seed"], beschreibung=dd["beschreibung"], **kw)

    def variante_anlegen(self):
        """Noch eine Variante: erzeugt (gleiche Einstellungen, neuer Seed) oder – bei Dateien – aus einer Datei."""
        if not self.tid:
            return
        from app.ui.ton.erzeugen import einreihen
        from core.dienste import geraeusche
        pid, tid = self.kontext.projekt, self.tid
        e = geraeusche.letzte_erzeugung(pid, tid)
        if e:
            einreihen(self.fenster, self.kontext, tid, e["prompt"], self.t.get("name", ""), dauer_s=e.get("dauer_s"),
                      varianten=1, steps=e.get("steps"), beschreibung=e.get("beschreibung", ""))
            return
        from PySide6.QtWidgets import QFileDialog
        pf, _ = QFileDialog.getOpenFileName(self, "Datei für die neue Variante", str(Path.home()),
                                            "Ton (*.wav *.ogg *.mp3 *.flac *.opus);;Alle Dateien (*)")
        if pf:
            self.variante_aus_datei(pf)

    def variante_aus_datei(self, pfad):
        from core.dienste import geraeusche
        pid, tid = self.kontext.projekt, self.tid

        def fertig(ok, erg):
            if not ok:
                self.fenster.melde(f"Variante anlegen ging nicht: {erg}", "fehler")
                return
            self.fenster.melde(f"Variante {erg['manifest'].get('variante')} angelegt (v{erg['version']}).", "ok")
            self.kontext.aktualisieren()
            if self.tid == tid:
                self.oeffnen(tid, erg["version"])
        self.hg.starte(geraeusche.variante_aus_datei, pid, tid, pfad, fertig=fertig)

    def _job(self, e: dict):
        j = (e or {}).get("job") or {}
        if j.get("art") != "ton" or j.get("status") != "fertig":
            return
        d = j.get("daten") or {}
        if self.tid and d.get("ton") == self.tid and d.get("projekt") == self.kontext.projekt:
            vs = (j.get("ergebnis") or {}).get("versionen") or []
            self.oeffnen(self.tid, vs[0] if vs else None)

    def _vd(self, n=None) -> Path | None:
        if not self.tid:
            return None
        return kern.wert("ton.version_pfad", self.kontext.projekt, self.tid, n if n is not None else self.version, standard=None)

    def _vorversion(self) -> int | None:
        """Vergleichsversion für „B: vorher“: die Basis (z. B. das Original vor der Umwandlung), sonst die vorige."""
        alle = self.t.get("versionen") or []
        basis = (self.man or {}).get("basis")
        if isinstance(basis, int) and basis in alle and self.version is not None and basis != self.version:
            return basis
        vs = [n for n in alle if self.version is not None and n < self.version]
        return vs[-1] if vs else None

    def _welle_laden(self):
        vd = self._vd()
        if vd is None or not (vd / "ton.wav").is_file():
            self.welle.setze(None, 0)
            return
        t = _ton()
        huelle, lg = t.huellkurve(vd / "ton.wav", 900)
        vor = None
        vv = self._vorversion()
        if vv is not None:
            vvd = self._vd(vv)
            if vvd is not None and (vvd / "ton.wav").is_file():
                vor, _ = t.huellkurve(vvd / "ton.wav", 900)
        self._huelle_a, self._huelle_b = huelle, vor
        self.welle.setze(huelle, lg)
        self._marken()

    def _marken(self):
        vd = self._vd()
        ws = _ton().wuensche(vd) if vd else []
        self.welle.marken = [(w["nr"], w["zeit_s"], w.get("erledigt")) for w in ws if w.get("zeit_s") is not None]
        self.welle.update()

    def _quelle_laden(self, behalten=False):
        if self.ab.index() == 1:
            vv = self._vorversion()
            vd = self._vd(vv) if vv is not None else None
            self.welle.vergleich = self._huelle_b if vd is not None else None
            if vd is not None:
                self.spieler.laden(vd / "ton.wav", behalten)
        else:
            self.welle.vergleich = None
            vd = self._vd()
            pfad = self._vorschau if (self._vorschau and self._regler_an()) else (vd / "ton.wav" if vd else None)
            if pfad:
                self.spieler.laden(pfad, behalten)
        self.welle.update()

    # ---------- Wiedergabe
    def _umschalten(self):
        if not self.spieler.verfuegbar:
            self.fenster.melde(self.spieler.grund or "Wiedergabe nicht verfügbar", "warn")
            return
        self.spieler.umschalten()

    def _stopp(self):
        self.spieler.stop()
        self._pos(0.0)

    def _schleife(self, an: bool):
        self.spieler.schleife = an

    def _pos(self, s: float):
        self.welle.position_setzen(s)
        self.l_pos.setText(f"{zeit(s)} / {zeit(self.welle.laenge)}")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and self.tid:
            self._umschalten()
            return
        super().keyPressEvent(e)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.spieler.pause()

    # ---------- Regler
    def regler_werte(self) -> dict:
        return {k: r.wert() for k, r in self.regler.items()}

    def regler_setzen(self, werte: dict):
        for k, v in werte.items():
            if k in self.regler:
                self.regler[k].setze(v, still=True)
        self._geaendert()

    def _regler_an(self) -> bool:
        return bool(_ton().regler_geaendert(self.regler_werte()))

    def zuruecksetzen(self, still: bool = False):
        for r in self.regler.values():
            r.setze(r.std, still=True)
        self._vorschau = None
        self.l_rechnet.setText("")
        self.welle.trimm = (0.0, 0.0)
        if hasattr(self, "_huelle_a") and not still:
            self.welle.setze(self._huelle_a, self.welle.laenge if self.welle.laenge else 0)
            self._welle_laden()
            self._quelle_laden(behalten=True)

    def _geaendert(self):
        w = self.regler_werte()
        self.welle.trimm = (w["trim_anfang_s"], w["trim_ende_s"])
        self.welle.update()
        if self.tid and self.version is not None:
            self.l_rechnet.setText("…")
            self._entprellen.start()

    def _vorschau_rechnen(self):
        if not self.tid:
            return
        if not self._regler_an():
            self._vorschau = None
            self.l_rechnet.setText("")
            self._quelle_laden(behalten=True)
            return
        self._lauf += 1
        nr = self._lauf
        ziel = self._tmp / f"vorschau_{nr}.wav"
        pid, tid, v, werte = self.kontext.projekt, self.tid, self.version, self.regler_werte()
        self.l_rechnet.setText("⏳ rechnet …")

        def arbeit():
            t = _ton()
            t.vorschau_rendern(pid, tid, werte, ziel, v)
            h, lg = t.huellkurve(ziel, 900)
            return ziel, h, lg

        def fertig(ok, erg):
            if nr != self._lauf:                    # inzwischen weiter geschoben: verwerfen
                return
            if not ok:
                self.l_rechnet.setText("⚠ " + str(erg)[:80])
                return
            alt = self._vorschau
            self._vorschau, h, lg = erg
            self.l_rechnet.setText("")
            if self.ab.index() == 0:
                self.welle.huelle, self.welle.laenge = h, lg
                self.welle.trimm = (0.0, 0.0)
                self.welle.update()
                self._quelle_laden(behalten=True)
            if alt and alt != self._vorschau:
                QTimer.singleShot(2500, lambda p=alt: p.unlink(missing_ok=True))
        self.hg.starte(arbeit, fertig=fertig)

    def speichern(self):
        if not self.tid or not self._regler_an():
            self.fenster.melde("Die Regler stehen alle auf Standard – es gibt nichts zu speichern.", "info")
            return
        pid, tid, v, werte = self.kontext.projekt, self.tid, self.version, self.regler_werte()
        self.b_speichern.setEnabled(False)
        self.l_rechnet.setText("⏳ speichert …")

        def fertig(ok, erg):
            self.b_speichern.setEnabled(True)
            self.l_rechnet.setText("")
            if not ok:
                self.fenster.melde(f"Speichern ging nicht: {erg}", "fehler")
                return
            protokoll.log(f"Ton {tid}: v{erg['version']} aus Reglern")
            self.fenster.melde(f"v{erg['version']} gespeichert – Regler-Stellungen stehen im Manifest.", "ok")
            self.kontext.aktualisieren()
            self.oeffnen(tid, erg["version"])
        self.hg.starte(lambda: _ton().bearbeiten(pid, tid, werte, v), fertig=fertig)

    # ---------- Wünsche
    def _stelle(self, s):
        self.welle.stelle = s
        self.welle.update()
        if s is None:
            self.l_stelle.setText("Allgemeiner Wunsch (fürs ganze Stück). Klick in die Wellenform für eine Stelle.")
        else:
            self.l_stelle.setText(f"📍 Wunsch bei {zeit(s)} – schreib, was dort anders sein soll.")
            self.spieler.springen(s)

    def wunsch_hinzufuegen(self):
        text = self.wunsch_text.toPlainText().strip()
        if not self.tid or not text:
            self.fenster.melde("Schreib erst auf, was anders sein soll.", "info")
            return
        ok, w = kern.rufe("ton.wunsch_hinzu", self.kontext.projekt, self.tid, text, self.welle.stelle, self.version)
        if not ok:
            self.fenster.melde(f"Ging nicht: {w}", "fehler")
            return
        self.wunsch_text.clear()
        self._stelle(None)
        self._marken()
        self._rechts()

    def _wunsch_haken(self, nr: int, an: bool):
        kern.rufe("ton.wunsch_erledigt", self.kontext.projekt, self.tid, nr, self.version, an)
        self._marken()
        self._rechts()

    def _wunsch_weg(self, nr: int):
        kern.rufe("ton.wunsch_loeschen", self.kontext.projekt, self.tid, nr, self.version)
        self._marken()
        self._rechts()

    def _rechts(self):
        t = _ton()
        for lay in (self.k_mess.layout(), self.wliste, self.k_info.layout()):
            while lay.count():
                it = lay.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
        if not self.tid:
            return
        m = self.man.get("messung") or {}
        ml = self.k_mess.layout()
        ml.addWidget(label("Messung", "h3"))
        werte = [("Länge", zeit(m.get("laenge_s"))),
                 ("Lautheit", f"{m['lufs']:.1f} LUFS".replace(".", ",") if m.get("lufs") is not None else "–"),
                 ("True Peak", f"{m['true_peak_dbtp']:.1f} dBTP".replace(".", ",") if m.get("true_peak_dbtp") is not None else "–"),
                 ("Kanäle", "mono" if m.get("kanaele") == 1 else "stereo" if m.get("kanaele") == 2 else "–"),
                 ("Klasse", t.KLASSEN.get(self.man.get("klasse") or "", {}).get("text", "–"))]
        ml.addWidget(label("  ·  ".join(f"{a}: {b}" for a, b in werte), "text", wort=True))
        for pk in t.pruefung(self.kontext.projekt, self.man) if self.man else []:
            ml.addWidget(ampel_zeile(pk["ok"], PUNKTE.get(pk["punkt"], pk["punkt"]), pk["text"]))
        vd = self._vd()
        ws = t.wuensche(vd) if vd else []
        for w in ws:
            fz = QFrame()
            fz.setProperty("rolle", "wunsch")
            h = QHBoxLayout(fz)
            h.setContentsMargins(10, 6, 10, 6)
            stelle = f"bei {zeit(w['zeit_s'])}: " if w.get("zeit_s") is not None else "allgemein: "
            tx = label(f"{w['nr']}. {stelle}{w['text']}", "text", wort=True)
            if w.get("erledigt"):
                tx.setStyleSheet(f"color: {FARBEN['dim']}; text-decoration: line-through;")
            h.addWidget(tx, 1)
            if w.get("zeit_s") is not None:
                h.addWidget(knopf("▶", "leise", lambda _=False, s=w["zeit_s"]: (self.spieler.springen(max(0, s - 0.5)),
                                                                                self.spieler.abspielen())))
            h.addWidget(knopf("✓" if not w.get("erledigt") else "↺", "leise",
                              lambda _=False, nr=w["nr"], an=not w.get("erledigt"): self._wunsch_haken(nr, an)))
            h.addWidget(knopf("✕", "leise", lambda _=False, nr=w["nr"]: self._wunsch_weg(nr)))
            self.wliste.addWidget(fz)
        if not ws:
            self.wliste.addWidget(label("Noch keine Wünsche.", "klein"))
        il = self.k_info.layout()
        il.addWidget(label("Angaben", "h3"))
        felder = [("Rolle", self.t.get("rolle")), ("Zeile", self.t.get("line_id")), ("Text", self.t.get("text")),
                  ("Sprache", self.t.get("sprache")), ("Lizenz", t._lizenz_text(self.t.get("lizenz"))),
                  ("Gruppe", self.t.get("gruppe")), ("Aktion", self.t.get("aktion")),
                  ("Bezug", " · ".join(f"{k}: {v}" for k, v in (self.t.get("bezug") or {}).items())),
                  ("Quelle", self.man.get("quelle")), ("Zielstimme", (self.man.get("stimme_herkunft") or {}).get("name")),
                  ("Variante", self.man.get("variante")),
                  ("Prompt", (self.man.get("erzeugung") or {}).get("prompt")),
                  ("Seed", (self.man.get("erzeugung") or {}).get("seed")),
                  ("Regler", ", ".join(f"{t.REGLER[k][0]} {v:g}" for k, v in
                                                                          (self.man.get("regler") or {}).items() if k in t.REGLER))]
        for a, b in felder:
            if b:
                il.addWidget(label(f"<b>{a}:</b> {b}", "text", wort=True))
        bz = self.t.get("bezug") or {}
        if bz.get("modell") and bz.get("bereich") and not bz.get("zustand"):     # AU4: zurück zum 3D-Modell (Clip)
            self.b_zum_modell = knopf("🧊 Zum Modell", "leise", lambda _=False, bz=dict(bz): self.zum_modell(bz),
                                      ("Zum Modell", "Öffnet das 3D-Modell, an dessen Clip dieser Ton hängt – dort hörst du "
                                       "ihn beim Abspielen mit."))
            self.b_zum_modell.setObjectName("ton_zum_modell")
            il.addWidget(zeile(self.b_zum_modell, "|"))
        er = self.man.get("erkannt")
        if er:
            farbe = FARBEN["ok"] if er.get("passt") else FARBEN["warn"]
            zus = "" if er.get("passt") else (f" – fehlt: {' '.join(er.get('fehlt') or []) or '–'}; anders: "
                                              f"{' '.join(er.get('zuviel') or []) or '–'}")
            il.addWidget(label(f"<span style='color:{farbe}'>Whisper hat verstanden: „{er.get('text')}“"
                               f" ({round(100 * er.get('quote', 0))} %){zus}</span>", "text", wort=True))

    # ---------- Entscheiden
    def nachbessern(self):
        if not self.tid:
            return
        text = self.wunsch_text.toPlainText().strip()
        ok, erg = kern.rufe("ton.nachbessern", self.kontext.projekt, self.tid, self.version, text)
        if not ok:
            self.fenster.melde(str(erg).replace("ValueError: ", ""), "warn")
            return
        self.wunsch_text.clear()
        protokoll.log(f"Ton nachbessern: {self.kontext.projekt}/{erg['auftrag']}")
        st = kern.wert("ki_verbindung.status", standard={}) or {}
        self.fenster.melde("Zurückgegeben – deine Wünsche stehen im Chat." +
                           (f" {st.get('kurz', 'Die KI')} holt sie ab." if st.get("verbunden") else
                            " Gerade ist keine KI verbunden; sie warten dort."), "ok")
        try:
            self.kontext.chat_gesendet.emit({"bereich": "ton", "modell": _ton().schluessel(self.tid), "version": self.version})
        except (AttributeError, RuntimeError, TypeError):
            pass
        self.kontext.aktualisieren()
        self.oeffnen(self.tid, self.version)

    def abnehmen(self):
        if not self.tid:
            return
        vd = self._vd()
        offen = [w for w in _ton().wuensche(vd) if not w.get("erledigt")] if vd else []
        if offen and QMessageBox.question(self, "Noch offene Wünsche",
                                          f"Es gibt noch {len(offen)} offene Wünsche. Trotzdem abnehmen?") != QMessageBox.Yes:
            return
        pid, tid, v = self.kontext.projekt, self.tid, self.version
        self.b_ab.setEnabled(False)

        def fertig(ok, erg):
            self.b_ab.setEnabled(True)
            if not ok:
                self.fenster.melde(str(erg).replace("PermissionError: ", ""), "warn")
                return
            protokoll.log(f"Ton abgenommen {pid}/{tid} v{v}")
            self.fenster.melde(f"Abgenommen. Das Paket liegt in „{erg['lieferung']}“.", "ok")
            self.kontext.aktualisieren()
            self.oeffnen(tid, v)
            if hasattr(self.fenster, "feiern"):                   # AB1: nach der Arbeit, dann läuft es flüssig
                self.fenster.feiern("✓ Abgenommen – Paket liegt bereit")
        self.hg.starte(lambda: _ton().abnehmen(pid, tid, v), fertig=fertig)

    def verwerfen(self):
        if not self.tid:
            return
        if QMessageBox.question(self, "Verwerfen", f"Version v{self.version} verwerfen?") != QMessageBox.Yes:
            return
        kern.rufe("ton.verwerfen", self.kontext.projekt, self.tid, self.version)
        self.kontext.aktualisieren()
        self.oeffnen(self.tid, self.version)

    def freigabe(self):
        if not self.tid:
            return
        dlg = FreigabeDialog(self, self.t.get("freigabe") or self.man.get("freigabe"))
        if dlg.exec():
            ok, w = kern.rufe("ton.felder_setzen", self.kontext.projekt, self.tid, self.version, freigabe=dlg.daten())
            self.fenster.melde("Freigabe gespeichert." if ok else f"Ging nicht: {w}", "ok" if ok else "fehler")
            self.oeffnen(self.tid, self.version)

    def closeEvent(self, e):
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().closeEvent(e)

    def __del__(self):
        try:
            shutil.rmtree(self._tmp, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
