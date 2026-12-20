"""Bibliothek, Wissen, Chat (später)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QComboBox, QFileDialog, QFrame, QGridLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget, QLabel

from app import kern
from app.ui.bausteine import h2, karte, knopf, label, mit_mikro, zeile


class BibliothekAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 14, 14, 14)
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Suchen: „Kiste“, „Zaun“ …")
        self.suche.setFixedWidth(240)
        self.lizenz = QComboBox()
        self.lizenz.addItems(["Alle Lizenzen", "nur CC0", "CC0 + CC-BY", "nur eigene", "ohne NC/ND (Spiele)", "mit Warnung"])
        l.addWidget(zeile(h2("Bibliothek & fremde Assets"), "|", self.suche, self.lizenz,
                          knopf("⬇ Importieren …", klick=self._importieren)))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        self.innen = QWidget()
        self.raster = QGridLayout(self.innen)
        self.raster.setSpacing(10)
        sc.setWidget(self.innen)
        l.addWidget(sc, 1)
        self.suche.textChanged.connect(self.neu)
        self.lizenz.currentIndexChanged.connect(self.neu)
        kontext.daten_geaendert.connect(self.neu)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        self.neu()

    def _importieren(self):
        pfade, _ = QFileDialog.getOpenFileNames(self, "Dateien importieren")
        if pfade:
            self.fenster.importieren(pfade)

    def neu(self, *_):
        k = self.kontext
        while self.raster.count():
            w = self.raster.takeAt(0).widget()
            if w:
                w.deleteLater()
        such, lf = self.suche.text().strip().lower(), self.lizenz.currentIndex()
        eintraege = []
        for bid, bname, mid, m in k.modelle_flach():
            md = kern.wert("projekte.modell_pfad", k.projekt, bid, mid)
            if md is None or not m.get("versionen"):
                continue
            n = m["versionen"][-1]
            vd = md / "versionen" / f"v{n}"
            man = kern.wert("versionen.manifest_lesen", vd, standard={})
            lic = (man.get("lizenz") or {}).get("art", "unbekannt")
            if such and such not in m["name"].lower():
                continue
            lic = kern.wert("lizenzen.normal", lic, standard=lic)
            stufe = (kern.wert("lizenzen.info", lic, standard={}) or {}).get("stufe", "warnung")
            if lf == 1 and lic != "CC0" or lf == 2 and lic not in ("CC0", "CC-BY") or lf == 3 and lic != "eigen":
                continue
            if lf == 4 and ("NC" in lic or "ND" in lic or stufe == "warnung") or lf == 5 and stufe != "warnung":
                continue
            eintraege.append((m["name"], lic, n, vd))
        for i, (name, lic, n, vd) in enumerate(eintraege):
            c = karte()
            pm = QLabel("📦")
            pm.setProperty("rolle", "kachelbild")
            pm.setAlignment(Qt.AlignCenter)
            pm.setFixedHeight(110)
            vor = sorted((vd / "vorschau").glob("*.png")) if (vd / "vorschau").is_dir() else []
            if vor:
                pm.setText("")
                pm.setPixmap(QPixmap(str(vor[0])).scaled(QSize(150, 106), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            c.layout().addWidget(pm)
            t = label(name, "fett")
            c.layout().addWidget(t)
            gesperrt = "NC" in lic
            c.layout().addWidget(label(f"{lic} · v{n}" + (" · für Lieferung gesperrt" if gesperrt else ""),
                                       "bad" if gesperrt or lic == "unbekannt" else "ok"))
            self.raster.addWidget(c, i // 4, i % 4)
        if not eintraege:
            self.raster.addWidget(label("Noch nichts in der Bibliothek. Fertige Modelle und importierte Assets erscheinen hier.", "dim"), 0, 0)
        self.raster.setRowStretch(len(eintraege) // 4 + 1, 1)


class WissenAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.kontext = kontext
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 14, 14, 14)
        l.addWidget(h2("Wissensbasis"))
        self.frage = QLineEdit()
        self.frage.setPlaceholderText("Frag etwas: „Welche Polygonzahl für Gebäude?“")
        self.frage.returnPressed.connect(self.neu)
        l.addWidget(zeile(mit_mikro(self.frage), knopf("Suchen", "primaer", self.neu)))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        self.innen = QWidget()
        self.spalte = QVBoxLayout(self.innen)
        self.spalte.setAlignment(Qt.AlignTop)
        sc.setWidget(self.innen)
        sc.setMaximumWidth(900)
        l.addWidget(sc, 1)
        l.addWidget(label("Auch abfragbar von anderen Sessions (MCP). Im Prototyp ist das eine einfache Textsuche in Profil und Wissensordner.",
                          "klein", wort=True))
        kontext.daten_geaendert.connect(self.neu)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        self.neu()

    def neu(self, *_):
        k = self.kontext
        while self.spalte.count():
            w = self.spalte.takeAt(0).widget()
            if w:
                w.deleteLater()
        karten = []
        if k.projekt:
            b = k.budgets()
            if b:
                karten.append((f"{k.projekt_name()} · Budgets", "aus Profil",
                               ", ".join(f"{n} ≤ {g:,} Dreiecke".replace(",", " ") for n, g in b.items())))
            pd = kern.projekt_dir(k.projekt)
            if pd and (pd / "wissen").is_dir():
                for p in sorted((pd / "wissen").glob("*.md")):
                    try:
                        karten.append((p.stem, "Projektwissen", p.read_text(encoding="utf-8")[:1500]))
                    except OSError:
                        pass
        suche = self.frage.text().strip().lower()
        if suche:
            karten = [c for c in karten if suche in (c[0] + c[2]).lower()]
        for titel, quelle, text in karten:
            c = karte()
            c.layout().addWidget(zeile(label(titel, "fett"), label(quelle, "dim"), "|"))
            c.layout().addWidget(label(text, wort=True))
            self.spalte.addWidget(c)
        if not karten:
            self.spalte.addWidget(label("Noch kein Wissen gespeichert." if not suche else "Nichts gefunden.", "dim"))


class ChatAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        l = QVBoxLayout(self)
        l.setAlignment(Qt.AlignCenter)
        box = QFrame()
        box.setProperty("rolle", "leerbox")
        box.setObjectName("leerbox")
        box.setMaximumWidth(560)
        v = QVBoxLayout(box)
        v.setContentsMargins(30, 30, 30, 30)
        sym = label("💭", "symbol_gross")
        sym.setAlignment(Qt.AlignCenter)
        v.addWidget(sym)
        t = h2("Chat – kommt später")
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)
        text = label("Hier kann später direkt mit einer KI gesprochen werden: ohne API über die vorhandenen Anmeldungen "
                     "(Claude Code, Codex) oder Ollama im Netz, mit API über einen eigenen Schlüssel.\n\n"
                     "Bis dahin steuert die KI das Programm von außen (MCP).", "dim", wort=True)
        text.setAlignment(Qt.AlignCenter)
        v.addWidget(text)
        l.addWidget(box, 0, Qt.AlignCenter)
