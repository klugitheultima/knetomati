"""Rezeptbuch in „🧠 Wissen“ (WB1): Art wählen → Rezept → Vorbilder → Skript ansehen; Import/Export, Freigabe.

Fremder Code wird hier nie ausgeführt, nur angezeigt. Importierte Rezepte und Vorschläge der KI sind erst nach der
Freigabe (Knopf „✓ Freigeben“) für die KI nutzbar."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QScrollArea, QSplitter, QVBoxLayout,
                               QWidget)

from app import kern
from app.theme import FARBEN, etikett_stil
from app.ui import faul
from app.ui.bausteine import karte, knopf, label, zeile
from app.ui.panel_stil import Hinweiskarte

SYMBOL = {"figur": "🧍", "baum": "🌳", "gebaeude": "🏠", "fahrzeug": "🚗", "bahn": "🚆", "kiste": "📦",
          "gehaeuse": "🗄️", "industrie": "🏗️", "bauwerk": "🧱", "strecke": "🛣️", "sonstiges": "📘"}
ORT_TEXT = {"mitgeliefert": "mitgeliefert", "werkstatt": "Werkstatt (alle Projekte)", "projekt": "nur dieses Projekt"}
FREIGABE_TEXT = {"freigegeben": "freigegeben", "zu_pruefen": "⚠ zu prüfen", "vorschlag": "💡 Vorschlag der KI"}
WARNUNG_FREMD = ("Code aus fremder Quelle – vor Nutzung ansehen. Das Rezept ist für die KI erst nutzbar, wenn du es "
                 "freigibst. Knet-O-MatI führt die Vorlage nie selbst aus.")


def frage(parent, titel: str, text: str, ja: str, nein: str = "Abbrechen") -> bool:
    from app.ui.entscheidung import frage as _frage
    return _frage(parent, titel, text, ja, nein)


def datei_oeffnen(parent) -> str:
    pfad, _ = QFileDialog.getOpenFileName(parent, "Rezept importieren", "", "Rezepte (*.knetrezept)")
    return pfad


def datei_speichern(parent, vorschlag: str) -> str:
    pfad, _ = QFileDialog.getSaveFileName(parent, "Rezept exportieren", vorschlag, "Rezepte (*.knetrezept)")
    return pfad


def _chip(text: str, farbe: str) -> QLabel:
    c = label(text, None)
    c.setStyleSheet(etikett_stil(farbe))
    return c


class CodeDialog(QDialog):
    """Vorlage-Code nur ansehen (schreibgeschützt), kopieren – nie ausführen."""

    def __init__(self, parent, titel: str, code: str, warnung: str = ""):
        super().__init__(parent)
        self.setWindowTitle(titel)
        self.resize(900, 640)
        l = QVBoxLayout(self)
        if warnung:
            w = label("⚠ " + warnung, "warn", wort=True)
            w.setStyleSheet(f"color: {FARBEN['warn']}; font-weight: bold;")
            l.addWidget(w)
        self.text = QPlainTextEdit(code or "(keine Vorlage)")
        self.text.setReadOnly(True)
        f = QFont("monospace")
        f.setStyleHint(QFont.Monospace)
        self.text.setFont(f)
        l.addWidget(self.text, 1)
        l.addWidget(zeile(knopf("📋 Kopieren", klick=lambda: QGuiApplication.clipboard().setText(code or "")), "|",
                          knopf("Schließen", "primaer", self.accept)))


class ExportDialog(QDialog):
    def __init__(self, parent, rezepte: list[dict], gewaehlt: str | None, mit_projekt: bool):
        super().__init__(parent)
        self.setWindowTitle("Rezepte exportieren")
        self.resize(520, 520)
        l = QVBoxLayout(self)
        l.addWidget(label("Welche Rezepte sollen in die Datei (.knetrezept)?", "h3"))
        self.liste = QListWidget()
        for r in rezepte:
            it = QListWidgetItem(f"{SYMBOL.get(r.get('art'), '📘')} {r.get('titel')}")
            it.setData(Qt.UserRole, r["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if r["id"] == gewaehlt else Qt.Unchecked)
            self.liste.addItem(it)
        l.addWidget(self.liste, 1)
        self.bilder = QCheckBox("Vorschaubilder der Rezepte mitgeben")
        self.bilder.setChecked(True)
        self.vorbilder = QCheckBox("Vorbilder aus dem Projekt mitgeben (Bilder deiner Modelle)")
        self.vorbilder.setEnabled(mit_projekt)
        l.addWidget(self.bilder)
        l.addWidget(self.vorbilder)
        l.addWidget(label("Projektdaten und private Pfade kommen nie automatisch mit. Vor dem Export wird geprüft.",
                          "dim", wort=True))
        l.addWidget(zeile("|", knopf("Abbrechen", klick=self.reject), knopf("Weiter …", "primaer", self.accept)))

    def auswahl(self) -> list[str]:
        return [self.liste.item(i).data(Qt.UserRole) for i in range(self.liste.count())
                if self.liste.item(i).checkState() == Qt.Checked]


class RezepteAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self._gewaehlt: tuple[str, str] | None = None        # (id, ort)
        self.setAcceptDrops(True)
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        self.art = QComboBox()
        self.art.addItem("Alle Arten", "")
        m = kern.modul("rezepte")
        for k, t in (getattr(m, "ARTEN", None) or {k: k for k in SYMBOL}).items():
            self.art.addItem(f"{SYMBOL.get(k, '📘')} {t}", k)
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Suchen: „Treppe“, „Baum“, „Kiste“ …")
        self.suche.setMinimumWidth(300)
        self.b_import = knopf("⬇ Importieren …", klick=self._importieren,
                              tip=("Rezept importieren", "Eine .knetrezept-Datei holen (oder einfach hierher ziehen). "
                                                         "Fremder Code wird nicht ausgeführt – du gibst ihn erst frei."))
        self.b_export = knopf("⬆ Exportieren …", klick=self._exportieren,
                              tip=("Rezept exportieren", "Rezepte als .knetrezept-Datei weitergeben (ohne Projektdaten)."))
        l.addWidget(zeile(self.art, self.suche, "|", self.b_import, self.b_export))
        l.addWidget(label("1. Art wählen  2. Rezept anklicken  3. Vorbilder und Skript ansehen. "
                          "Deine KI-Assistenten schauen hier vor dem Bauen nach.", "dim", wort=True))
        teiler = QSplitter(Qt.Horizontal)
        self.liste = QListWidget()
        self.liste.setMinimumWidth(240)
        self.liste.setSpacing(3)
        self.liste.currentItemChanged.connect(self._auswahl)
        from app.ui import chat_kontext                 # CH1: Rezepte in den schwebenden Chat ziehen
        chat_kontext.ziehbar(self.liste, lambda it: [{"art": "rezept", "rezept": it.data(Qt.UserRole)[0],
                                                       "titel": it.text().split("  ", 1)[-1].strip()}]
                             if it.data(Qt.UserRole) else [])
        teiler.addWidget(self.liste)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        self.detail = QWidget()
        self.spalte = QVBoxLayout(self.detail)
        self.spalte.setAlignment(Qt.AlignTop)
        sc.setWidget(self.detail)
        teiler.addWidget(sc)
        teiler.setStretchFactor(1, 1)
        teiler.setSizes([280, 620])
        l.addWidget(teiler, 1)
        self.art.currentIndexChanged.connect(self.neu)
        self.suche.textChanged.connect(self.neu)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        self.neu()

    # ------------------------------------------------------------------ Liste
    def _projekt(self):
        return getattr(self.kontext, "projekt", None) or None

    def _rezepte(self) -> list[dict]:
        return kern.wert("rezepte.suchen", self.suche.text().strip(), self.art.currentData() or None, None,
                         self._projekt(), nur_nutzbar=False, standard=[]) or []

    def neu(self, *_):
        if faul.aufschieben(self, self.neu):
            return
        alt = self._gewaehlt
        self.liste.blockSignals(True)
        self.liste.clear()
        ziel = None
        for r in self._rezepte():
            zusatz = ""
            if not r.get("aktiv", True):
                zusatz = "  (aus)"
            elif r.get("freigabe") != "freigegeben":
                zusatz = "  " + FREIGABE_TEXT.get(r.get("freigabe"), "")
            elif r.get("luecke"):
                zusatz = "  (Lücke)"
            it = QListWidgetItem(f"{SYMBOL.get(r.get('art'), '📘')}  {r.get('titel')}{zusatz}")
            it.setData(Qt.UserRole, (r["id"], r["ort"]))
            it.setToolTip(r.get("beschreibung", ""))
            self.liste.addItem(it)
            if alt and (r["id"], r["ort"]) == alt:
                ziel = it
        self.liste.blockSignals(False)
        if ziel is None and self.liste.count():
            ziel = self.liste.item(0)
        if ziel is not None:
            self.liste.setCurrentItem(ziel)
            self._auswahl(ziel)
        else:
            self._zeige(None)

    def showEvent(self, e):
        super().showEvent(e)
        faul.nachholen(self, self.neu)

    def _auswahl(self, it, _alt=None):
        if it is None:
            return
        rid, ort = it.data(Qt.UserRole)
        self._gewaehlt = (rid, ort)
        r = kern.wert("rezepte.holen", rid, self._projekt(), fuer_ki=False, ort=ort, standard=None)
        self._zeige(r)

    # ------------------------------------------------------------------ Detail
    def _leeren(self):
        while self.spalte.count():
            w = self.spalte.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _zeige(self, r: dict | None):
        self._leeren()
        self.aktuell = r
        if not r:
            self.spalte.addWidget(Hinweiskarte("📖", "Kein Rezept gefunden",
                                               "Wähle „Alle Arten“ oder ein anderes Suchwort – oder importiere ein Rezept."))
            return
        c = karte()
        cl = c.layout()
        cl.addWidget(label(f"{SYMBOL.get(r.get('art'), '📘')}  {r.get('titel')}", "h2", wort=True))
        chips = [_chip(ORT_TEXT.get(r["ort"], r["ort"]), FARBEN["cyan"])]
        fr = r.get("freigabe")
        chips.append(_chip(FREIGABE_TEXT.get(fr, fr or ""), FARBEN["ok"] if fr == "freigegeben" else FARBEN["warn"]))
        if not r.get("aktiv", True):
            chips.append(_chip("deaktiviert", FARBEN["dim"]))
        if r.get("luecke"):
            chips.append(_chip("Lücke: noch kein Baustein", FARBEN["warn"]))
        her = r.get("status_herkunft") or {}
        if her.get("art") == "import":
            chips.append(_chip(f"importiert aus {her.get('datei', '?')}", FARBEN["dim"]))
        cl.addWidget(zeile(*chips, "|"))
        if fr != "freigegeben":
            w = label("⚠ " + (WARNUNG_FREMD if fr == "zu_pruefen" else
                              "Vorschlag der KI – sieh dir Beschreibung und Skript an und gib frei, wenn es passt."),
                      "text", wort=True)
            w.setStyleSheet(f"color: {FARBEN['warn']}; font-weight: bold;")
            cl.addWidget(w)
        cl.addWidget(label(r.get("beschreibung", ""), "text", wort=True))
        if r.get("bausteine"):
            cl.addWidget(label("<b>Bausteine:</b> " + ", ".join(r["bausteine"]), "text", wort=True))
        if r.get("budgets"):
            cl.addWidget(label("<b>Dreiecke (höchstens):</b> " + ", ".join(
                f"{k}: {int(v):,}".replace(",", " ") for k, v in r["budgets"].items()), "text", wort=True))
        if r.get("parameter"):
            cl.addWidget(label("<b>Wichtige Einstellungen:</b><br>" + "<br>".join(
                f"• {k}: {v}" for k, v in r["parameter"].items()), "text", wort=True))
        if r.get("tipps"):
            cl.addWidget(label("<b>Tipps:</b><br>" + "<br>".join(f"• {t}" for t in r["tipps"]), "text", wort=True))
        if r.get("bilder"):
            cl.addWidget(self._bildreihe(r["bilder"][:3], 260))
        knoepfe = [knopf("📄 Skript ansehen", "primaer", self._skript,
                         tip=("Skript ansehen", "Die Vorlage (vorlage.py) lesen und kopieren. Sie wird nicht ausgeführt."))]
        if fr != "freigegeben":
            knoepfe.append(knopf("✓ Freigeben", klick=self._freigeben,
                                 tip=("Freigeben", "Erst danach nutzt deine KI dieses Rezept.")))
        knoepfe.append(knopf("Deaktivieren" if r.get("aktiv", True) else "Aktivieren", klick=self._aktiv))
        if r["ort"] != "mitgeliefert":
            knoepfe.append(knopf("🗑 Löschen", klick=self._loeschen))
        cl.addWidget(zeile(*knoepfe, "|"))
        self.spalte.addWidget(c)
        self._vorbilder(r)

    def _bildreihe(self, bilder: list[str], breite: int) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        for b in bilder:
            pm = faul.vorschau(b, breite)
            if pm.isNull():
                continue
            lab = QLabel()
            lab.setPixmap(pm.scaledToWidth(breite, Qt.SmoothTransformation))
            h.addWidget(lab)
        h.addStretch(1)
        return w

    def _vorbilder(self, r: dict):
        c = karte()
        cl = c.layout()
        cl.addWidget(label("Vorbilder", "h3"))
        vb = r.get("vorbilder") or []
        if not self._projekt():
            cl.addWidget(label("Öffne ein Projekt, um gelungene Modelle zu diesem Rezept zu sehen.", "dim", wort=True))
        elif not vb:
            cl.addWidget(label("Noch kein Vorbild in diesem Projekt. Nach der Abnahme trägt die KI gelungene Modelle "
                               "hier ein (rezept_vorbild) – dann siehst du Bild und Skript.", "dim", wort=True))
        for v in vb:
            z = QWidget()
            h = QHBoxLayout(z)
            h.setContentsMargins(0, 0, 0, 0)
            if v.get("bilder"):
                h.addWidget(self._bildreihe(v["bilder"][:1], 160))
            text = (f"<b>{v['modell']} v{v['version']}</b> · {v.get('status') or '?'}"
                    + (f" · {v['dreiecke']:,} Dreiecke".replace(",", " ") if v.get("dreiecke") else "")
                    + (f"<br>{v['notiz']}" if v.get("notiz") else "")
                    + ("<br>Bauplan: " + ", ".join(v.get("skripte") or []) if v.get("bauplan") else
                       "<br>ohne Bauplan"))
            h.addWidget(label(text, "text", wort=True), 1)
            sp = QVBoxLayout()
            sp.addWidget(knopf("🧊 In 3D", klick=lambda _=False, v_=v: self._oeffnen(v_)))
            if v.get("bauplan"):
                sp.addWidget(knopf("📄 Bauplan", klick=lambda _=False, v_=v: self._bauplan(v_)))
            h.addLayout(sp)
            cl.addWidget(z)
        self.spalte.addWidget(c)

    # ------------------------------------------------------------------ Aktionen
    def _skript(self):
        r = self.aktuell or {}
        CodeDialog(self, f"Vorlage – {r.get('titel', '')}", r.get("vorlage", ""),
                   WARNUNG_FREMD if r.get("freigabe") == "zu_pruefen" else "").exec()

    def _bauplan(self, v: dict):
        vd = kern.wert("projekte.version_pfad", self._projekt(), v["bereich"], v["modell"], v["version"])
        idx = kern.wert("bauplan.lesen", vd, True, standard=None) if vd else None
        if not idx:
            return
        teile = []
        for e in idx.get("dateien") or []:
            teile.append(f"# ===== {e.get('datei')}  (Herkunft: {e.get('herkunft')})\n{e.get('inhalt', '')}")
        CodeDialog(self, f"Bauplan – {v['modell']} v{v['version']}", "\n\n".join(teile)).exec()

    def _oeffnen(self, v: dict):
        self.kontext.waehle(v["bereich"], v["modell"], v["version"])
        self.kontext.gehe_zu.emit("ansicht")

    def _freigeben(self):
        r = self.aktuell or {}
        if not frage(self, "Rezept freigeben?",
                     "Hast du Beschreibung und Skript angesehen? Nach der Freigabe nutzt deine KI dieses Rezept beim "
                     "Bauen (sie führt die Vorlage dann in Blender aus).", "✓ Freigeben", "Abbrechen"):
            return
        kern.rufe("rezepte.freigeben", r["id"], r["ort"], self._projekt())
        self.neu()

    def _aktiv(self):
        r = self.aktuell or {}
        kern.rufe("rezepte.aktiv_setzen", r["id"], r["ort"], not r.get("aktiv", True), self._projekt())
        self.neu()

    def _loeschen(self):
        r = self.aktuell or {}
        if not frage(self, "Rezept löschen?", f"„{r.get('titel')}“ entfernen? (Es landet in der Werkstatt unter "
                     "rezepte/_geloescht.)", "🗑 Löschen", "Abbrechen"):
            return
        kern.rufe("rezepte.loeschen", r["id"], r["ort"], self._projekt())
        self._gewaehlt = None
        self.neu()

    def importieren_datei(self, pfad: str) -> dict | None:
        ok, erg = kern.rufe("rezepte.importieren", pfad, "werkstatt", None)
        if not ok:
            self.kontext.meldung.emit(f"Import abgelehnt: {erg}")
            return None
        n = len(erg["rezepte"])
        self.kontext.meldung.emit(f"{n} Rezept(e) importiert – {WARNUNG_FREMD}")
        if erg["rezepte"]:
            self._gewaehlt = (erg["rezepte"][0]["id"], "werkstatt")
            self.art.setCurrentIndex(0)
            self.suche.clear()
        self.neu()
        return erg

    def _importieren(self):
        pfad = datei_oeffnen(self)
        if pfad:
            self.importieren_datei(pfad)

    def _exportieren(self):
        alle = kern.wert("rezepte.alle", self._projekt(), standard=[]) or []
        d = ExportDialog(self, alle, (self._gewaehlt or (None,))[0], bool(self._projekt()))
        if not d.exec():
            return
        ids = d.auswahl()
        if not ids:
            return
        self.exportieren_mit(ids, d.bilder.isChecked(), d.vorbilder.isChecked())

    def exportieren_mit(self, ids: list[str], mit_bildern: bool = True, mit_vorbildern: bool = False,
                        ziel: str | None = None) -> dict | None:
        pr = kern.wert("rezepte.export_pruefen", ids, self._projekt(), mit_bildern, mit_vorbildern,
                       standard={"warnungen": []})
        trotzdem = False
        if pr.get("warnungen"):
            if not frage(self, "Vor dem Export prüfen",
                         "In den Rezepten steht etwas, das vielleicht nicht nach außen gehört:\n\n• "
                         + "\n• ".join(pr["warnungen"][:12]) + "\n\nTrotzdem exportieren?",
                         "Trotzdem exportieren", "Abbrechen"):
                return None
            trotzdem = True
        ziel = ziel or datei_speichern(self, str(Path.home() / f"{ids[0] if len(ids) == 1 else 'rezepte'}.knetrezept"))
        if not ziel:
            return None
        ok, erg = kern.rufe("rezepte.exportieren", ids, ziel, self._projekt(), mit_bildern, mit_vorbildern, trotzdem)
        self.kontext.meldung.emit(f"Exportiert: {Path(erg['datei']).name}" if ok else f"Export fehlgeschlagen: {erg}")
        return erg if ok else None

    # ------------------------------------------------------------------ Drag & Drop
    @staticmethod
    def _rezeptdateien(mime) -> list[str]:
        if not mime.hasUrls():
            return []
        return [u.toLocalFile() for u in mime.urls() if u.toLocalFile().endswith(".knetrezept")]

    def dragEnterEvent(self, e):
        if self._rezeptdateien(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for p in self._rezeptdateien(e.mimeData()):
            self.importieren_datei(p)
        e.acceptProposedAction()
