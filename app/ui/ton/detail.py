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
from app.ui.ton.wellenform import Wellenform

ENTPRELLEN_MS = 300
PUNKTE = {"laenge": "Länge", "lautheit": "Lautheit", "spitze": "Spitze", "true_peak": "True Peak", "lizenz": "Lizenz",
          "freigabe": "Freigabe", "trocken": "Trocken geliefert"}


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
        self.v_combo.setToolTip("Version")
        self.v_combo.activated.connect(lambda _i: self.oeffnen(self.tid, self.v_combo.currentData()))
        self.kopf = zeile(knopf("← Übersicht", "leise", lambda: self.fenster.zeige("ton_uebersicht")), self.titel,
                          self.chip_art, self.chip_status, "|", label("Version", "dim"), self.v_combo)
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

    def meldungs_zeile(self):
        return self.kopf, self.kopf.rect()

    # ---------- Laden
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
        for w in (self.chip_art, self.chip_status, self.v_combo):
            w.setVisible(bool(self.tid))
        if not self.tid:
            self.titel.setText("Ton")
            self.welle.setze(None, 0)
            return
        vs = self.t.get("versionen") or []
        self.version = version if version in vs else (vs[-1] if vs else None)
        self.v_combo.clear()
        for n in reversed(vs):
            self.v_combo.addItem(f"v{n}", n)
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
        self.ab.setze(0)
        self.ab.knoepfe[1].setEnabled(self._vorversion() is not None)
        for b in (self.b_spielen, self.b_schleife, self.b_speichern, self.b_nach, self.b_ab, self.b_weg):
            b.setEnabled(has)
        self.b_freigabe.setVisible(art == "stimme")
        self._welle_laden()
        self._quelle_laden()
        self._rechts()

    def _vd(self, n=None) -> Path | None:
        if not self.tid:
            return None
        return kern.wert("ton.version_pfad", self.kontext.projekt, self.tid, n if n is not None else self.version, standard=None)

    def _vorversion(self) -> int | None:
        vs = [n for n in (self.t.get("versionen") or []) if self.version is not None and n < self.version]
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
                  ("Quelle", self.man.get("quelle")), ("Regler", ", ".join(f"{t.REGLER[k][0]} {v:g}" for k, v in
                                                                          (self.man.get("regler") or {}).items() if k in t.REGLER))]
        for a, b in felder:
            if b:
                il.addWidget(label(f"<b>{a}:</b> {b}", "text", wort=True))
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
            if hasattr(self.fenster, "feiern"):
                self.fenster.feiern("Abgenommen!")
            self.kontext.aktualisieren()
            self.oeffnen(tid, v)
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
