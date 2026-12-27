"""Dialoge: Feedback, Import, Neuer Auftrag, Modell wählen/anlegen (Aussehen laut Entwurf)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPlainTextEdit, QTableWidget, QVBoxLayout, QWidget)

from app import kern, protokoll
from app.hintergrund import Hintergrund
from app.ui.bausteine import (Ablage, Segment, h2, knopf, label, mit_mikro, textfeld, zeile)
from app.ui.diktat_knopf import wache

ART_TEXT = {"referenz": "Referenzbild", "ki_eingabe": "Eingabe für KI", "vorlage": "Vorlage zum Nachbearbeiten",
            "rohform": "Rohform", "textur": "Textur", "fremd_asset": "Fremdes Asset"}
try:
    from core.dienste import lizenzen as _liz
    LIZENZEN = list(_liz.ARTEN)
except Exception:  # noqa: BLE001
    _liz = None
    LIZENZEN = ["eigen", "CC0", "CC-BY", "CC-BY-SA", "CC-BY-NC", "unklar"]


def _meldung(parent, text: str):
    """Freundlicher Hinweis ohne Absturz."""
    k = getattr(parent, "kontext", None)
    if k is not None:
        k.meldung.emit(text)
    protokoll.log(text)


class _Dialog(QDialog):
    def __init__(self, parent, titel: str, breite=520):
        super().__init__(parent)
        self.setWindowTitle(titel)
        self.setMinimumWidth(breite)
        self.l = QVBoxLayout(self)
        self.l.setContentsMargins(26, 22, 26, 22)
        self.l.setSpacing(8)
        self.kopf_titel = label(titel, "h1")
        from app.theme import kopf_schrift
        kopf_schrift(self.kopf_titel, 26)
        self.l.addWidget(self.kopf_titel)

    def paintEvent(self, e):
        """Dunkle Fläche mit leuchtendem Orange-Magenta-Streifen oben – gleiche Handschrift wie die Seiten."""
        from PySide6.QtGui import QColor, QLinearGradient, QPainter
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1d1436"))
        g = QLinearGradient(0, 0, self.width(), 0)
        g.setColorAt(0, QColor("#ff8a2a"))
        g.setColorAt(0.6, QColor("#ff4f9a"))
        g.setColorAt(1, QColor(255, 43, 214, 0))
        p.fillRect(0, 0, self.width(), 4, g)

    def fuss(self, ok_text: str, ok_klick, diktat: QWidget | None = None, leer_ok: bool = True):
        """OK-Knopf + Abbrechen. ``diktat``: diktierbares Feld – läuft dort noch ein Diktat, wird erst übertragen,
        dann ``ok_klick`` ausgeführt. Strg+Enter wirkt wie der OK-Knopf."""
        klick = wache(diktat, ok_klick, lambda: self.ok, leer_ok) if diktat is not None else ok_klick
        self.ok = knopf(ok_text, "primaer", klick)
        self.l.addSpacing(6)
        self.l.addWidget(zeile("|", knopf("Abbrechen", klick=self.reject), self.ok))
        for taste in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(taste), self, activated=self.ok.click)

    def feld(self, text: str):
        self.l.addWidget(label(text, "dim"))


# ---------------------------------------------------------------------------
class FeedbackDialog(_Dialog):
    def __init__(self, fenster, kontext):
        super().__init__(fenster, "💬 Feedback")
        self.kontext = kontext
        self._png = None
        try:   # Bildschirmfoto VOR dem Öffnen des Dialogs
            pm: QPixmap = fenster.grab()
            b = QBuffer()
            b.open(QIODevice.WriteOnly)
            pm.save(b, "PNG")
            self._png = bytes(b.data())
        except Exception:
            self._png = None
        self.l.addWidget(label("Bleibt auf diesem Rechner. Die KI holt es ab und meldet zurück, was sie umgesetzt hat.",
                               "dim", wort=True))
        self.art = Segment(["🐞 Fehler", "💡 Wunsch", "❓ Frage"])
        self.l.addWidget(self.art)
        self.text = textfeld(hoehe=110, platzhalter="Was ist passiert / was wünschst du dir? (🎤 zum Diktieren)")
        self.l.addWidget(mit_mikro(self.text))
        self.mit_bild = QCheckBox("Bildschirmfoto anhängen")
        self.mit_bild.setChecked(self._png is not None)
        self.mit_bild.setEnabled(self._png is not None)
        self.mit_log = QCheckBox("Protokoll und aktuellen Stand anhängen")
        self.mit_log.setChecked(True)
        self.l.addWidget(self.mit_bild)
        self.l.addWidget(self.mit_log)
        self.hinweis = label("", "bad", wort=True)
        self.hinweis.hide()
        self.l.addWidget(self.hinweis)
        self.fuss("Senden", self._senden, diktat=self.text, leer_ok=False)

    def _senden(self):
        text = self.text.toPlainText().strip()
        if not text:                    # früher stumm: Klick schien „nicht zu funktionieren“
            self.hinweis.setText("Bitte schreib oder diktiere erst, was passiert ist oder was du dir wünschst.")
            self.hinweis.show()
            self.text.setFocus()
            return
        art = ["fehler", "wunsch", "frage"][self.art.index()]
        prot = ""
        if self.mit_log.isChecked():
            k = self.kontext
            prot = (f"Projekt: {k.projekt}\nBereich: {k.bereich}\nModell: {k.modell}\nVersion: {k.version}\n\n"
                    + protokoll.text())
        ok, wert = kern.rufe("feedback.senden", art, text, self._png if self.mit_bild.isChecked() else None, prot)
        if ok:
            _meldung(self.parent(), "Feedback gespeichert – danke!")
            self.accept()
        else:
            self.l.addWidget(label("Konnte nicht gespeichert werden: " + str(wert), "bad", wort=True))


# ---------------------------------------------------------------------------
class ImportDialog(_Dialog):
    """Dateien importieren: Art, Einheit, Herkunft/Lizenz vorgeschlagen, Ziel wählen."""

    def __init__(self, fenster, kontext, pfade: list[str], bereich="", modell=""):
        super().__init__(fenster, f"⬇ {len(pfade)} Datei{'en' if len(pfade) != 1 else ''} importieren", 760)
        self.kontext = kontext
        self.pfade = [str(p) for p in pfade]
        self.hg = Hintergrund(self)
        self.tab = QTableWidget(len(pfade), 4)
        self.tab.setHorizontalHeaderLabels(["Datei", "Was ist das?", "Einheit", "Herkunft / Lizenz"])
        self.tab.verticalHeader().hide()
        self.tab.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tab.setSelectionMode(QTableWidget.NoSelection)
        self.tab.setFixedHeight(min(60 + 38 * len(pfade), 260))
        self.hinweise = []
        for i, p in enumerate(self.pfade):
            v = kern.wert("import_dateien.vorschlag", p, standard={"art": "referenz", "einheit": None, "hinweis": ""})
            sym = "📷" if Path(p).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp") else "📐"
            self.tab.setCellWidget(i, 0, label(f"{sym} {Path(p).name}"))
            ca = QComboBox()
            for k, t in ART_TEXT.items():
                ca.addItem(t, k)
            ca.setCurrentIndex(max(0, ca.findData(v["art"])))
            self.tab.setCellWidget(i, 1, ca)
            ce = QComboBox()
            ce.addItems(["–", "mm", "cm", "m"])
            if v.get("einheit"):
                ce.setCurrentText(v["einheit"])
            self.tab.setCellWidget(i, 2, ce)
            cl = QComboBox()
            cl.addItems(LIZENZEN)
            cl.setMinimumWidth(150)
            cl.currentIndexChanged.connect(self._lizenz_hinweis)
            self.tab.setCellWidget(i, 3, cl)
            if v.get("hinweis"):
                self.hinweise.append(f"{Path(p).name}: {v['hinweis']}")
        self.tab.setColumnWidth(1, 190)
        self.tab.setColumnWidth(2, 80)
        self.tab.setColumnWidth(3, 170)
        for r in range(len(pfade)):
            self.tab.setRowHeight(r, 36)
        self.l.addWidget(self.tab)
        if self.hinweise:
            self.l.addWidget(label("\n".join(self.hinweise), "warn", wort=True))
        self.feld("Wohin?")
        self.c_proj = QComboBox()
        for p in kern.wert("projekte.liste", standard=[]):
            self.c_proj.addItem(p["name"], p["id"])
        self.c_proj.setCurrentIndex(max(0, self.c_proj.findData(kontext.projekt)))
        self.c_ber = QComboBox()
        self.c_mod = QComboBox()
        self.l.addWidget(zeile(self.c_proj, self.c_ber, self.c_mod))
        self.c_proj.currentIndexChanged.connect(self._bereiche)
        self.c_ber.currentIndexChanged.connect(self._modelle)
        self._vorwahl = (bereich, modell)
        self._bereiche()
        self.kopie = QCheckBox("Original bleibt, wo es ist (Kopie in quellen/, mit Prüfsumme)")
        self.kopie.setChecked(True)
        self.kopie.setEnabled(False)
        self.l.addWidget(self.kopie)
        self.notiz = QLineEdit()
        self.notiz.setPlaceholderText("Notiz dazu (optional) …")
        self.l.addWidget(mit_mikro(self.notiz))
        self.liz_hinweis = label("", "warn", wort=True)
        self.l.addWidget(self.liz_hinweis)
        self.liz_urheber = QLineEdit()
        self.liz_urheber.setPlaceholderText("Urheber (wer hat es gemacht?)")
        self.liz_quelle = QLineEdit()
        self.liz_quelle.setPlaceholderText("Quelle (Internetadresse, wo es herkommt)")
        self.liz_felder = QWidget()
        lf = QVBoxLayout(self.liz_felder)
        lf.setContentsMargins(0, 0, 0, 0)
        lf.addWidget(label("Namensnennung nötig – bitte angeben, das kommt später in die CREDITS.md:", "dim", wort=True))
        lf.addWidget(self.liz_urheber)
        lf.addWidget(self.liz_quelle)
        self.l.addWidget(self.liz_felder)
        self.l.addWidget(label("Die Lizenz sperrt nichts – das Programm weist nur darauf hin.", "klein"))
        self.status = label("", "dim", wort=True)
        self.l.addWidget(self.status)
        self.fuss("Importieren", self._los, diktat=self.notiz)
        self._lizenz_hinweis()

    def _gewaehlte_lizenzen(self) -> list[str]:
        return [self.tab.cellWidget(i, 3).currentText() for i in range(self.tab.rowCount())]

    def _lizenz_hinweis(self, *_):
        """Deutlicher, farbiger Hinweis zu den gewählten Lizenzen (sperrt nichts)."""
        arten = list(dict.fromkeys(self._gewaehlte_lizenzen()))
        infos = [_liz.info(a) for a in arten] if _liz else []
        stufe = _liz.schlimmste(i["stufe"] for i in infos) if infos else "ok"
        zeilen = [("⚠ " if i["stufe"] == "warnung" else "ℹ ") + i["text"] for i in infos if i["stufe"] != "ok"]
        self.liz_hinweis.setText("\n".join(zeilen))
        self.liz_hinweis.setProperty("rolle", "bad" if stufe == "warnung" else "warn")
        self.liz_hinweis.style().unpolish(self.liz_hinweis)
        self.liz_hinweis.style().polish(self.liz_hinweis)
        self.liz_hinweis.setVisible(bool(zeilen))
        self.liz_felder.setVisible(any(a.startswith("CC-BY") for a in arten))

    def _bereiche(self):
        self.c_ber.blockSignals(True)
        self.c_ber.clear()
        pid = self.c_proj.currentData()
        baum = kern.wert("projekte.baum", pid, standard={"bereiche": []}) if pid else {"bereiche": []}
        self._baum = baum
        for b in baum["bereiche"]:
            self.c_ber.addItem(b["name"], b["id"])
        self.c_ber.addItem("+ neuer Bereich", "+neu")
        vb = self._vorwahl[0]
        if vb:
            self.c_ber.setCurrentIndex(max(0, self.c_ber.findData(vb)))
        self.c_ber.blockSignals(False)
        self._modelle()

    def _modelle(self):
        self.c_mod.clear()
        bid = self.c_ber.currentData()
        for b in self._baum["bereiche"]:
            if b["id"] == bid:
                for m in b["modelle"]:
                    self.c_mod.addItem(f"{m['name']} (vorhanden)", m["id"])
        self.c_mod.addItem("+ neues Modell", "+neu")
        if self._vorwahl[1]:
            i = self.c_mod.findData(self._vorwahl[1])
            if i >= 0:
                self.c_mod.setCurrentIndex(i)

    def _los(self):
        pid = self.c_proj.currentData()
        if not pid:
            self.status.setText("Bitte zuerst ein Projekt anlegen (Projekt & Dateien).")
            return
        bid = self.c_ber.currentData()
        if bid == "+neu":
            name = self.notiz.text().strip() or "Neu"
            ok, bid = kern.rufe("projekte.bereich_anlegen", pid, name)
            if not ok:
                self.status.setText(str(bid))
                return
        mid = self.c_mod.currentData()
        if mid == "+neu":
            basis = Path(self.pfade[0]).stem.replace("_", " ").title()
            ok, mid = kern.rufe("projekte.modell_anlegen", pid, bid, basis)
            if not ok:
                self.status.setText(str(mid))
                return
        zeilen = []
        for i, p in enumerate(self.pfade):
            art = self.tab.cellWidget(i, 1).currentData()
            ein = self.tab.cellWidget(i, 2).currentText()
            lic = self.tab.cellWidget(i, 3).currentText()
            herk = "eigen" if lic == "eigen" else "Netz"
            if self.notiz.text().strip():
                herk += ": " + self.notiz.text().strip()
            zeilen.append((p, art, None if ein == "–" else ein, herk, lic))
        urheber, quelle_url = self.liz_urheber.text().strip(), self.liz_quelle.text().strip()

        def arbeit():
            fehler = []
            for p, art, ein, herk, lic in zeilen:
                by = lic.startswith("CC-BY")
                ok, w = kern.rufe("import_dateien.importieren", pid, bid, mid, p, art, ein, herk, lic,
                                  urheber if by else "", quelle_url if by else "")
                if not ok:
                    fehler.append(f"{Path(p).name}: {w}")
            return fehler

        def fertig(ok, fehler):
            self.ok.setEnabled(True)
            if ok and not fehler:
                _meldung(self.parent(), f"{len(zeilen)} Datei(en) importiert.")
                self.kontext.setze_projekt(pid)
                self.kontext.aktualisieren()
                self.kontext.waehle(bid, mid, self.kontext.version)
                self.accept()
            else:
                self.status.setText("Probleme:\n" + "\n".join(fehler if ok else [str(fehler)]))
        self.ok.setEnabled(False)
        self.status.setText("Kopiere …")
        self.hg.starte(arbeit, fertig=fertig)


# ---------------------------------------------------------------------------
MASS_WAS = [("Höhe", "hoehe"), ("Länge", "laenge"), ("Breite", "breite"), ("Tiefe", "tiefe"), ("Grundriss", "grundriss")]
MASS_ART = [("genau", "genau"), ("höchstens", "hoechstens"), ("mindestens", "mindestens"), ("Bereich", "bereich")]


def parse_wert(text: str):
    """„8–12“ -> (8, 12, True); „20 × 16,8“ -> (20, 16.8, False); „0,9“ -> (0.9, None, False)."""
    zahlen = [float(z.replace(",", ".")) for z in re.findall(r"\d+(?:[.,]\d+)?", text)]
    if not zahlen:
        return None
    bereich = bool(re.search(r"\d\s*[-–—]\s*\d", text))
    return zahlen[0], (zahlen[1] if len(zahlen) > 1 else None), bereich


class MassZeile(QWidget):
    def __init__(self):
        super().__init__()
        l = QHBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(6)
        self.was = QComboBox()
        for t, k in MASS_WAS:
            self.was.addItem(t, k)
        self.wert = QLineEdit()
        self.wert.setPlaceholderText("z. B. 8–12")
        self.einheit = QComboBox()
        self.einheit.addItems(["m", "cm", "mm"])
        self.art = QComboBox()
        for t, k in MASS_ART:
            self.art.addItem(t, k)
        for w, s in ((self.was, 2), (self.wert, 2), (self.einheit, 1), (self.art, 2)):
            l.addWidget(w, s)

    def als_dict(self):
        p = parse_wert(self.wert.text())
        if p is None:
            return None
        w1, w2, bereich = p
        art = self.art.currentData()
        if bereich:
            art = "bereich"
        return {"was": self.was.currentData(), "wert": w1, "wert2": w2, "einheit": self.einheit.currentText(), "art": art}


class NeuerAuftragDialog(_Dialog):
    def __init__(self, fenster, kontext):
        super().__init__(fenster, "+ Neuer Auftrag")
        self.kontext = kontext
        self.anhaenge: list[str] = []
        self.ergebnis = None
        self.feld("Titel")
        self.titel = QLineEdit()
        self.l.addWidget(self.titel)
        self.feld("Was soll entstehen?")
        self.was = textfeld(hoehe=90)
        self.l.addWidget(mit_mikro(self.was))
        self.feld("Bereich")
        self.bereich = QComboBox()
        self.bereich.setEditable(True)
        for b in kontext.baum().get("bereiche", []):
            self.bereich.addItem(b["name"], b["id"])
        if kontext.bereich:
            self.bereich.setCurrentIndex(max(0, self.bereich.findData(kontext.bereich)))
        self.l.addWidget(self.bereich)
        self.feld("Weg")
        self.weg = Segment(["KI", "Skript", "Hand", "Fremd"])
        self.l.addWidget(self.weg)
        self.feld("Maße (das Programm passt das Modell automatisch an)")
        self.mass_box = QVBoxLayout()
        self.mass_box.setSpacing(4)
        self.l.addLayout(self.mass_box)
        self.zeilen: list[MassZeile] = []
        self._mass_dazu()
        self.l.addWidget(zeile(knopf("+ weiteres Maß", klick=self._mass_dazu), "|"))
        self.l.addWidget(label("Einheit und Achsen kommen aus dem Projektprofil (z. B. Godot: Meter, +Y oben; Unreal: cm, Z oben).",
                               "klein", wort=True))
        self.ablage = Ablage("Referenzbilder / Dateien hierher ziehen")
        self.ablage.dateien.connect(self._anhaenge)
        self.ablage.geklickt.connect(self._waehle_dateien)
        self.l.addWidget(self.ablage)
        self.liste = label("", "klein", wort=True)
        self.l.addWidget(self.liste)
        self.nacht = QCheckBox("im Nachtbetrieb abarbeiten")
        self.l.addWidget(self.nacht)
        self.fehler = label("", "bad", wort=True)
        self.l.addWidget(self.fehler)
        self.fuss("Anlegen", self._anlegen, diktat=self.was)

    def _mass_dazu(self):
        z = MassZeile()
        self.zeilen.append(z)
        self.mass_box.addWidget(z)

    def _anhaenge(self, pfade):
        self.anhaenge += [p for p in pfade if p not in self.anhaenge]
        self.liste.setText("Anhänge: " + ", ".join(Path(p).name for p in self.anhaenge))

    def _waehle_dateien(self):
        from PySide6.QtWidgets import QFileDialog
        pfade, _ = QFileDialog.getOpenFileNames(self, "Referenzen wählen")
        if pfade:
            self._anhaenge(pfade)

    def _anlegen(self):
        k = self.kontext
        titel = self.titel.text().strip()
        if not titel:
            self.fehler.setText("Bitte einen Titel eingeben.")
            return
        if not k.projekt:
            self.fehler.setText("Bitte zuerst ein Projekt anlegen (Projekt & Dateien).")
            return
        bname = self.bereich.currentText().strip() or "Allgemein"
        bid = self.bereich.currentData() if self.bereich.currentText() == self.bereich.itemText(self.bereich.currentIndex()) else None
        if not bid:
            ok, bid = kern.rufe("projekte.bereich_anlegen", k.projekt, bname)
            if not ok:
                self.fehler.setText(str(bid))
                return
        ok, mid = kern.rufe("projekte.modell_anlegen", k.projekt, bid, titel)
        if not ok:
            self.fehler.setText(str(mid))
            return
        masse = [m for m in (z.als_dict() for z in self.zeilen) if m]
        daten = {"titel": titel, "projekt": k.projekt, "bereich": bid, "modell": mid,
                 "weg": ["ki", "skript", "hand", "fremd"][self.weg.index()], "absender": "timo",
                 "nacht": self.nacht.isChecked(), "masse": masse,
                 "beschreibung": self.was.toPlainText().strip(),
                 "anhaenge": [Path(p).name for p in self.anhaenge]}
        b = k.budgets().get(bid)
        if b:
            daten["max_dreiecke"] = b
        ok, a = kern.rufe("auftraege.anlegen", k.projekt, daten)
        if not ok:
            self.fehler.setText(str(a))
            return
        # Anhänge neben auftrag.md ablegen
        pd = kern.projekt_dir(k.projekt)
        if pd and self.anhaenge:
            for ad in (pd / "auftraege").glob(f"*_{a['id']}"):
                (ad / "anhaenge").mkdir(exist_ok=True)
                for p in self.anhaenge:
                    try:
                        shutil.copy2(p, ad / "anhaenge" / Path(p).name)
                    except OSError:
                        pass
        self.ergebnis = a
        _meldung(self.parent(), f"Auftrag „{titel}“ angelegt.")
        k.aktualisieren()
        self.accept()


# ---------------------------------------------------------------------------
class ModellWahlDialog(_Dialog):
    """Für „Kneten“: Ziel-Modell wählen oder ein neues anlegen."""

    def __init__(self, fenster, kontext, vorschlag_name=""):
        super().__init__(fenster, "Wohin gehört das Modell?", 440)
        self.kontext = kontext
        self.bereich_id = self.modell_id = None
        self.feld("Bereich")
        self.bereich = QComboBox()
        self.bereich.setEditable(True)
        for b in kontext.baum().get("bereiche", []):
            self.bereich.addItem(b["name"], b["id"])
        self.l.addWidget(self.bereich)
        self.feld("Name des neuen Modells")
        self.name = QLineEdit(vorschlag_name)
        self.l.addWidget(self.name)
        self.fehler = label("", "bad", wort=True)
        self.l.addWidget(self.fehler)
        self.fuss("Anlegen", self._ok)

    def _ok(self):
        k = self.kontext
        name = self.name.text().strip()
        if not name or not k.projekt:
            self.fehler.setText("Bitte einen Namen eingeben (und ein Projekt wählen).")
            return
        bid = self.bereich.currentData() if self.bereich.currentText() == self.bereich.itemText(self.bereich.currentIndex()) else None
        if not bid:
            ok, bid = kern.rufe("projekte.bereich_anlegen", k.projekt, self.bereich.currentText().strip() or "Allgemein")
            if not ok:
                self.fehler.setText(str(bid))
                return
        ok, mid = kern.rufe("projekte.modell_anlegen", k.projekt, bid, name)
        if not ok:
            self.fehler.setText(str(mid))
            return
        self.bereich_id, self.modell_id = bid, mid
        k.aktualisieren()
        self.accept()


class UebergabeDialog(_Dialog):
    """Zeigt den Satz, den man dem KI-Assistenten (Claude Code / Codex) geben kann – mit Kopieren-Knopf."""

    def __init__(self, parent, satz: str):
        super().__init__(parent, "🤖 KI-Assistent beauftragt", breite=520)
        self.satz = satz
        self.l.addWidget(label("Der Auftrag liegt im Eingang. Nichts startet von allein: Gib deinem KI-Assistenten "
                               "(Claude Code oder Codex) diesen Satz – er liest deine Wünsche und Markierungen und legt los.",
                               "dim", wort=True))
        self.feld_satz = QPlainTextEdit(satz)
        self.feld_satz.setReadOnly(True)
        self.feld_satz.setFixedHeight(64)
        self.l.addWidget(self.feld_satz)
        self.b_kopieren = knopf("📋 Kopieren", "primaer", self._kopieren)
        self.l.addSpacing(6)
        self.l.addWidget(zeile("|", knopf("Schließen", klick=self.accept), self.b_kopieren))

    def _kopieren(self):
        QGuiApplication.clipboard().setText(self.satz)
        self.b_kopieren.setText("✓ Kopiert")


class KiBauDialog(_Dialog):
    """Weg „Skript“: Auftrag ist freigegeben, die Übergabe-Notiz liegt schon in der Zwischenablage – was passiert jetzt?"""

    def __init__(self, parent, notiz: str, frisch_freigegeben: bool = True):
        super().__init__(parent, "🤖 Von KI bauen lassen", breite=600)
        self.notiz = notiz
        kopf = ("Der Auftrag ist freigegeben. " if frisch_freigegeben else "") + \
            "Die Übergabe-Notiz liegt in der Zwischenablage."
        self.l.addWidget(label(kopf, "h3", wort=True))
        self.feld_notiz = QPlainTextEdit(notiz)
        self.feld_notiz.setObjectName("ki_bau_notiz")
        self.feld_notiz.setReadOnly(True)
        self.feld_notiz.setFixedHeight(130)
        self.l.addWidget(self.feld_notiz)
        self.l.addWidget(label("So geht es weiter:", "abschnitt"))
        self.text_weiter = label(
            "①  Wechsle zu deiner KI-Sitzung (Claude Code oder Codex) und füge die Notiz ein (Strg+V).<br>"
            "②  Die KI baut das Modell mit Blender. Sobald sie anfängt, zeigt die Werkstatt „Wird gerade gebaut“.<br>"
            "③  Die fertige Version erscheint unter „Entscheiden“. Dort nimmst du sie ab – sonst musst du nichts tun.<br>"
            "<span style='font-size:13px'>Das Programm knetet hier nichts: Ein Skript-Auftrag wird gebaut, nicht aus dem Bild geknetet.</span>",
            "text", wort=True)
        self.text_weiter.setTextFormat(Qt.RichText)
        self.l.addWidget(self.text_weiter)
        self.b_kopieren = knopf("📋 Noch mal kopieren", klick=self._kopieren)
        self.l.addSpacing(6)
        self.l.addWidget(zeile("|", self.b_kopieren, knopf("Verstanden", "primaer", self.accept)))

    def _kopieren(self):
        QGuiApplication.clipboard().setText(self.notiz)
        self.b_kopieren.setText("✓ Kopiert")


class BildWarnDialog(_Dialog):
    """Vor dem Kneten: Das Bild sieht nicht nach einem einzelnen Objekt aus. Blockiert nicht – „Trotzdem kneten“ geht."""

    ZUSCHNEIDEN, KI, KNETEN, ABBRECHEN = "zuschneiden", "ki", "kneten", "abbrechen"

    def __init__(self, parent, pruefung: dict, mit_ki: bool = False, ki_text: str = "🤖 Von KI bauen lassen"):
        super().__init__(parent, "⚠ Bild prüfen", breite=700)
        self.wahl = self.ABBRECHEN
        self.text = label(f"<b>{pruefung.get('text', '')}</b>", "text", wort=True)
        self.text.setTextFormat(Qt.RichText)
        self.text.setObjectName("bildwarn_text")
        self.l.addWidget(self.text)
        gruende = "".join(f"• {g['text']}<br>" for g in pruefung.get("gruende", []))
        self.gruende = label(f"<b>{pruefung.get('datei', '')}</b><br>{gruende}", "dim", wort=True)
        self.gruende.setTextFormat(Qt.RichText)
        self.l.addWidget(self.gruende)
        self.l.addWidget(label("Gute Eingabe: ein Objekt, ganz im Bild, ruhiger Hintergrund, keine Schrift.", "klein", wort=True))
        self.b_zuschneiden = knopf("✂ Zuschneiden", "primaer", lambda: self._fertig(self.ZUSCHNEIDEN),
                                   ("Zuschneiden", "Öffnet das Zuschneiden-Werkzeug: Zieh einen Rahmen um ein einzelnes Objekt."))
        self.b_ki = knopf(ki_text, klick=lambda: self._fertig(self.KI))
        self.b_ki.setVisible(mit_ki)
        self.b_trotzdem = knopf("Trotzdem kneten", klick=lambda: self._fertig(self.KNETEN),
                                tip=("Trotzdem kneten", "Knetet das Bild so, wie es ist. Bei Übersichten kommt meist ein unbrauchbarer Klumpen heraus."))
        self.l.addSpacing(6)
        self.l.addWidget(zeile("|", self.b_ki, self.b_zuschneiden))
        self.l.addWidget(zeile(knopf("Abbrechen", klick=self.reject), "|", self.b_trotzdem))

    def _fertig(self, wahl: str):
        self.wahl = wahl
        self.accept()


# ---------------------------------------------------------------------------
class WunschAendernDialog(_Dialog):
    """„✎ Ändern“ an einem Wunsch: großes, mehrzeiliges Feld mit dem ganzen Text (Timo 27.12.: das einzeilige
    Eingabefeld zeigte nur einen Ausschnitt). Größe änderbar, 🎤 zum Diktieren, Strg+Enter übernimmt."""

    def __init__(self, parent, nr, text: str, frage: str = "Was soll sich an dieser Stelle ändern?"):
        super().__init__(parent, f"✎ Wunsch {nr} ändern", breite=640)
        self.setSizeGripEnabled(True)
        self.feld(frage)
        self.text = textfeld(hoehe=220, platzhalter="Dein Wunsch … (🎤 zum Diktieren)")
        self.text.setPlainText(text or "")
        self.text.setMinimumHeight(180)
        self.l.addWidget(mit_mikro(self.text), 1)
        self.fuss("Übernehmen", self._ok, diktat=self.text, leer_ok=False)
        self.resize(680, 420)
        self.text.setFocus()
        c = self.text.textCursor()
        c.movePosition(c.MoveOperation.End)
        self.text.setTextCursor(c)

    def _ok(self):
        if self.text.toPlainText().strip():
            self.accept()

    def wert(self) -> str:
        return self.text.toPlainText().strip()
