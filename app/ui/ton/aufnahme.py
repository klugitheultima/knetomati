"""Aufnahme-Ansicht: Textliste (Zeilen je Figur bzw. Rolle mit line_id, Sprache, Untertitel). Je Zeile ⏺ aufnehmen
(48 kHz mono), Pegelanzeige, ▶ anhören, neu aufnehmen. Danach prüft Whisper den Text; Stille wird getrimmt und das
Rauschen leicht gemindert. Lautheit wird nur gemessen (keine automatische Normalisierung, Vorgabe des Spiels)."""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLineEdit,
                               QPlainTextEdit, QProgressBar, QScrollArea, QVBoxLayout, QWidget)

from app import kern, protokoll
from app.hintergrund import Hintergrund
from app.theme import FARBEN, etikett_stil
from app.ui.bausteine import karte, knopf, label, mit_mikro, zeile
from app.ui.panel_stil import Hinweiskarte
from app.ui.ton import aufnahme_datum
from app.ui.ton.spieler import Spieler


def _ton():
    from core.dienste import ton
    return ton


class ZeilenKarte(QFrame):
    def __init__(self, seite, i: int, z: dict, info: dict | None):
        super().__init__()
        self.setProperty("rolle", "karte2")
        self.i, self.z = i, z
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 10, 14, 10)
        h.setSpacing(10)
        links = QVBoxLayout()
        links.setSpacing(3)
        kopf = QHBoxLayout()
        if z.get("rolle"):
            r = label(z["rolle"])
            r.setStyleSheet(etikett_stil(FARBEN["cyan"]))
            kopf.addWidget(r)
        kopf.addWidget(label(f"{z.get('line_id', '')} · {z.get('sprache', 'de')}", "klein"))
        kopf.addStretch(1)
        links.addLayout(kopf)
        t = label(f"„{z.get('text', '')}“", "text", wort=True)
        t.setStyleSheet("font-size: 17px;")
        links.addWidget(t)
        if z.get("untertitel") and z["untertitel"] != z.get("text"):
            links.addWidget(label(f"Untertitel: {z['untertitel']}", "klein", wort=True))
        self.status = label("", "klein", wort=True)
        links.addWidget(self.status)
        h.addLayout(links, 1)
        self.b_auf = knopf("⏺ Aufnehmen", "primaer", lambda: seite.aufnahme_umschalten(i),
                           tip=("Aufnehmen", "Startet die Aufnahme. Noch einmal klicken: Stopp – dann wird geprüft und gespeichert."))
        self.b_hoeren = knopf("▶", klick=lambda: seite.anhoeren(i), tip=("Anhören", "Die letzte Aufnahme dieser Zeile."))
        self.b_oeffnen = knopf("→", "leise", lambda: seite.fenster.ton_oeffnen(z["ton"]) if z.get("ton") else None,
                               tip=("Öffnen", "Im Detail: Wellenform, Regler, Abnehmen."))
        for b in (self.b_auf, self.b_hoeren, self.b_oeffnen):
            h.addWidget(b, 0, Qt.AlignVCenter)
        self.info(info)

    def info(self, info: dict | None):
        da = bool(self.z.get("ton") and info)
        self.b_hoeren.setEnabled(da)
        self.b_oeffnen.setEnabled(da)
        self.b_auf.setText("↻ Neu aufnehmen" if da else "⏺ Aufnehmen")
        if not da:
            self.status.setText("noch nicht aufgenommen")
            return
        m = info.get("manifest") or {}
        er = m.get("erkannt") or {}
        mess = m.get("messung") or {}
        teile = [f"✓ v{info['versionen'][-1]}" if info.get("versionen") else "✓"]
        if mess.get("laenge_s"):
            teile.append(f"{mess['laenge_s']:.1f} s".replace(".", ","))
        if mess.get("lufs") is not None:
            teile.append(f"{mess['lufs']:.1f} LUFS".replace(".", ","))
        if er:
            if er.get("passt"):
                teile.append(f"Text passt ({round(100 * er.get('quote', 0))} %)")
            else:
                teile.append(f"⚠ Abweichung: verstanden „{er.get('text', '')}“")
        self.status.setText(" · ".join(teile))
        self.status.setStyleSheet(f"color: {FARBEN['warn'] if er and not er.get('passt') else FARBEN['ok']};")

    def nimmt_auf(self, an: bool):
        self.b_auf.setText("⏹ Stopp" if an else ("↻ Neu aufnehmen" if self.z.get("ton") else "⏺ Aufnehmen"))


class EinfuegenDialog(QDialog):
    def __init__(self, eltern):
        super().__init__(eltern)
        self.setWindowTitle("Zeilen einfügen")
        self.setMinimumSize(620, 380)
        l = QVBoxLayout(self)
        l.addWidget(label("Eine Zeile je Satz. Formate: „line_id | Rolle | Text“, „Rolle: Text“ oder nur der Text.",
                          "dim", wort=True))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("probe.leitstelle.01 | Leitstelle | Zug 12, Einfahrt frei.\nHafenarbeiter: Vorsicht, Last!")
        l.addWidget(self.text, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Übernehmen")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        l.addWidget(bb)


class TonAufnahme(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.hg = Hintergrund(self)
        self.spieler = Spieler(self)
        self.aufnahme_fabrik = None            # Tests: Attrappe statt sounddevice
        self.transkribieren = None             # Tests: Ersatz für Whisper; None = core.dienste.ton.transkribieren
        self._auf = None
        self._aktiv: int | None = None
        self._karten: list[ZeilenKarte] = []
        self._tmp = Path(tempfile.mkdtemp(prefix="knetomati_aufnahme_"))
        self._pegel_timer = QTimer(self)
        self._pegel_timer.setInterval(50)
        self._pegel_timer.timeout.connect(self._pegel)
        self._baue()
        kontext.projekt_geaendert.connect(lambda _p: self.neu())
        kontext.daten_geaendert.connect(self.neu)
        self.neu()

    def _baue(self):
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(10)
        self.titel = label("Aufnahme", "h1")
        self.sprecher = QLineEdit()
        self.sprecher.setPlaceholderText("Wer spricht?")
        self.sprecher.setFixedWidth(170)
        self.einv = QCheckBox("einverstanden mit Verwendung und Umwandlung")
        self.einv.setToolTip("Pflicht für die Lieferung: Die sprechende Person ist einverstanden, dass die Aufnahme im "
                             "Projekt verwendet und die Stimme verfremdet bzw. umgewandelt wird.")
        l.addWidget(zeile(self.titel, "|", label("Sprecher/in", "dim"), self.sprecher, self.einv))
        l.addWidget(label("Sprich Zeile für Zeile ein. Danach prüft Whisper den Text, Stille vorn und hinten wird "
                          "abgeschnitten und das Rauschen leicht gemindert. Die Lautheit wird nur gemessen.", "dim", wort=True))
        mitte = QHBoxLayout()
        mitte.setSpacing(12)
        l.addLayout(mitte, 1)
        links = QVBoxLayout()
        mitte.addLayout(links, 3)
        self.rolle = QLineEdit()
        self.rolle.setPlaceholderText("Rolle")
        self.rolle.setFixedWidth(150)
        self.neu_text = QLineEdit()
        self.neu_text.setPlaceholderText("Neuer Satz zum Einsprechen …")
        self.neu_text.returnPressed.connect(self.zeile_neu)
        self.sprache = QComboBox()
        self.sprache.addItems(["de", "en"])
        links.addWidget(zeile(self.rolle, mit_mikro(self.neu_text), self.sprache, knopf("➕ Zeile", klick=self.zeile_neu),
                              knopf("📋 Einfügen …", klick=self.einfuegen,
                                    tip=("Zeilen einfügen", "Viele Zeilen auf einmal, z. B. aus einem Skript der KI.")),
                              strecken=None))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        innen = QWidget()
        self.spalte = QVBoxLayout(innen)
        self.spalte.setAlignment(Qt.AlignTop)
        self.spalte.setSpacing(8)
        sc.setWidget(innen)
        links.addWidget(sc, 1)
        rechts = QVBoxLayout()
        mitte.addLayout(rechts, 1)
        pk = karte()
        pk.layout().addWidget(label("Pegel", "h3"))
        self.pegel = QProgressBar()
        self.pegel.setRange(0, 100)
        self.pegel.setTextVisible(False)
        self.pegel.setFixedHeight(18)
        pk.layout().addWidget(self.pegel)
        self.mikro = label("", "klein", wort=True)
        pk.layout().addWidget(self.mikro)
        rechts.addWidget(pk)
        tk = karte()
        tk.layout().addWidget(label("Tipps fürs Kondensatormikrofon", "h3"))
        for titel, text in _ton().AUFNAHME_TIPPS:
            tk.layout().addWidget(label(f"<b>{titel}</b><br>{text}", "text", wort=True))
        rechts.addWidget(tk)
        rechts.addStretch(1)

    def meldungs_zeile(self):
        return self.titel.parentWidget(), self.titel.parentWidget().rect()

    # ---------- Liste
    def neu(self, *_):
        if self._aktiv is not None:
            return
        while self.spalte.count():
            w = self.spalte.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._karten = []
        k = self.kontext
        ok, txt = _ton().Aufnahme.verfuegbar() if self.aufnahme_fabrik is None else (True, "Attrappe")
        self.mikro.setText(("🎙️ Mikrofon bereit" if ok else f"⚠ {txt}") + " · 48 kHz mono")
        if not k.projekt:
            self.spalte.addWidget(Hinweiskarte("📁", "Kein Projekt gewählt", "Wähl oben ein Projekt."))
            return
        zs = kern.wert("ton.zeilen", k.projekt, standard=[]) or []
        for i, z in enumerate(zs):
            info = kern.wert("ton.lade", k.projekt, z["ton"], standard=None) if z.get("ton") else None
            c = ZeilenKarte(self, i, z, info)
            self._karten.append(c)
            self.spalte.addWidget(c)
        if not zs:
            h = Hinweiskarte("🎙️", "Noch keine Sprechtexte",
                             "Schreib oben einen Satz und drück ➕ – oder füge viele Zeilen auf einmal ein. Die KI kann "
                             "Texte auch über den Chat bzw. MCP (ton_anlegen mit art „stimme“) hierher schreiben.")
            h.setMaximumWidth(720)
            self.spalte.addWidget(h)

    def zeilen(self) -> list[dict]:
        return kern.wert("ton.zeilen", self.kontext.projekt, standard=[]) or []

    def zeile_neu(self):
        t = self.neu_text.text().strip()
        if not t or not self.kontext.projekt:
            return
        kern.rufe("ton.zeile_hinzu", self.kontext.projekt, t, self.rolle.text().strip(), "", self.sprache.currentText())
        self.neu_text.clear()
        self.neu()

    def einfuegen(self):
        if not self.kontext.projekt:
            return
        dlg = EinfuegenDialog(self)
        if dlg.exec():
            neu = _ton().zeilen_aus_text(dlg.text.toPlainText(), self.rolle.text().strip())
            for z in neu:
                z.setdefault("sprache", self.sprache.currentText())
            kern.rufe("ton.zeilen_setzen", self.kontext.projekt, self.zeilen() + neu)
            self.fenster.melde(f"{len(neu)} Zeilen übernommen.", "ok")
            self.neu()

    # ---------- Aufnehmen
    def _freigabe(self) -> dict | None:
        if self.sprecher.text().strip() and self.einv.isChecked():
            return {"person": self.sprecher.text().strip(), "einwilligung": True, "umwandlung": True,
                    "verwendung": ["Spiel"], "datum": aufnahme_datum()}
        return None

    def aufnahme_umschalten(self, i: int):
        if self._aktiv is None:
            self.aufnehmen(i)
        elif self._aktiv == i:
            self.stopp()

    def aufnehmen(self, i: int):
        t = _ton()
        if self.aufnahme_fabrik is None:
            ok, grund = t.Aufnahme.verfuegbar()
            if not ok:
                self.fenster.melde(f"Aufnahme geht nicht: {grund}", "warn")
                return
        self.spieler.stop()
        self._auf = t.Aufnahme(strom_fabrik=self.aufnahme_fabrik)
        try:
            self._auf.start()
        except Exception as e:  # noqa: BLE001
            self.fenster.melde(f"Aufnahme geht nicht: {e}", "fehler")
            self._auf = None
            return
        self._aktiv = i
        for c in self._karten:
            c.b_auf.setEnabled(c.i == i)
        self._karten[i].nimmt_auf(True)
        self._pegel_timer.start()
        if not self._freigabe():
            self.fenster.melde("Tipp: Trag oben ein, wer spricht, und hak das Einverständnis an – ohne Freigabe keine Lieferung.",
                               "info")

    def stopp(self):
        if self._auf is None or self._aktiv is None:
            return
        i = self._aktiv
        daten = self._auf.stop()
        self._auf = None
        self._pegel_timer.stop()
        self.pegel.setValue(0)
        karte_ = self._karten[i]
        karte_.nimmt_auf(False)
        if daten is None or len(daten) < 48000 * 0.3:
            self._aktiv = None
            for c in self._karten:
                c.b_auf.setEnabled(True)
            self.fenster.melde("Die Aufnahme war zu kurz.", "warn")
            return
        karte_.status.setText("⏳ prüft den Text und speichert …")
        z = dict(self.zeilen()[i])
        pid, frei = self.kontext.projekt, self._freigabe()
        roh = self._tmp / f"roh_{i}.wav"
        transkr = self.transkribieren

        def arbeit():
            t = _ton()
            t.wav_schreiben(roh, daten)
            erkannt = None
            try:
                if transkr is not None:
                    erkannt = transkr(roh)
                else:
                    from app.ui import diktat_knopf
                    erkannt = t.transkribieren(roh, diktat_knopf._hole_diktat())
            except Exception as e:  # noqa: BLE001 – Whisper fehlt o. ä.: trotzdem speichern
                protokoll.log(f"Whisper-Prüfung ausgelassen: {e}")
            return t.aufnahme_speichern(pid, roh, z, frei, tid=z.get("ton") or None, erkannt=erkannt)

        def fertig(ok, erg):
            self._aktiv = None
            if not ok:
                self.fenster.melde(f"Speichern ging nicht: {erg}", "fehler")
            else:
                er = (erg.get("manifest") or {}).get("erkannt") or {}
                if er and not er.get("passt"):
                    self.fenster.melde(f"Gespeichert – aber Whisper hat etwas anderes verstanden: „{er.get('text')}“", "warn")
                else:
                    self.fenster.melde(f"Aufnahme gespeichert (v{erg['version']}).", "ok")
            self.kontext.aktualisieren()
            self.neu()
        self.hg.starte(arbeit, fertig=fertig)

    def _pegel(self):
        if self._auf is not None:
            v = min(1.0, self._auf.pegel)
            self.pegel.setValue(int(v * 100))
            farbe = FARBEN["bad"] if v > 0.95 else (FARBEN["warn"] if v > 0.7 else FARBEN["ok"])
            self.pegel.setStyleSheet(f"QProgressBar::chunk {{ background: {farbe}; }}")

    def anhoeren(self, i: int):
        z = self.zeilen()[i] if i < len(self.zeilen()) else {}
        vd = kern.wert("ton.version_pfad", self.kontext.projekt, z.get("ton"), standard=None) if z.get("ton") else None
        if vd is None:
            return
        if not self.spieler.verfuegbar:
            self.fenster.melde(self.spieler.grund or "Wiedergabe nicht verfügbar", "warn")
            return
        self.spieler.laden(vd / "ton.wav")
        self.spieler.abspielen()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.spieler.pause()
