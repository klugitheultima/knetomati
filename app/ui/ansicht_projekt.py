"""Projekt & Dateien: Verbindung zum Spielprojekt, Ordnerbaum, Bestand übernehmen, neues Projekt."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLineEdit, QMenu, QScrollArea,
                               QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from app.theme import FARBEN
from app import kern
from app.hintergrund import Hintergrund
from app.ui.bausteine import h2, h3, karte, knopf, label, zeile
from app.ui.panel_stil import Hinweiskarte, leeren

ENGINES = [("Godot", "godot"), ("Web / three.js", "web"), ("Unreal", "unreal"), ("nur Dateien (STL/3D-Druck)", "dateien")]
KOMMENTAR = {"eingang": "Frisch hereingezogene Dateien, noch nicht zugeordnet",
             "lieferungen": "Fertige, abgenommene Modelle – hier holt dein Spiel sie ab",
             "wissen": "Projektwissen (privat)", "quellen": "Bilder, Skizzen, STL und fremde Dateien zum Modell",
             "versionen": "Jede Fassung des Modells (v1, v2, …) in einem eigenen Ordner",
             "bereiche": "Deine Modelle, nach Gruppen sortiert", "auftraege": "Aufträge (lesbare Textdateien)",
             "projekt.toml": "Einstellungen des Projekts", "CREDITS.md": "Lizenzen, automatisch geführt",
             "modell.glb": "Das 3D-Modell", "manifest.json": "Steckbrief der Version", "bericht.md": "Kurzbericht zur Version"}


def baum_text(wurzel: Path, tiefe=3) -> str:
    zeilen = [f"{wurzel.name}/"]

    def lauf(p: Path, vorn: str, t: int):
        try:
            eintraege = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name))
        except OSError:
            return
        eintraege = [e for e in eintraege if not e.name.startswith(".")]
        for i, e in enumerate(eintraege[:40]):
            letzt = i == len(eintraege[:40]) - 1
            kom = KOMMENTAR.get(e.name)
            zeilen.append(f"{vorn}{'└── ' if letzt else '├── '}{e.name}{'/' if e.is_dir() else ''}" + (f"    # {kom}" if kom else ""))
            if e.is_dir() and t > 1 and e.name != "vorschau":
                lauf(e, vorn + ("    " if letzt else "│   "), t - 1)
        if len(eintraege) > 40:
            zeilen.append(f"{vorn}… (+{len(eintraege) - 40} weitere)")
    lauf(wurzel, "", tiefe)
    return "\n".join(zeilen)


class ProjektAnsicht(QWidget):
    def __init__(self, fenster, kontext):
        super().__init__()
        self.fenster, self.kontext = fenster, kontext
        self.hg = Hintergrund(self)
        self._bestand: list[dict] = []
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        aussen.addWidget(sc)
        w = QWidget()
        sc.setWidget(w)
        gesamt = QVBoxLayout(w)
        gesamt.setContentsMargins(14, 14, 14, 14)
        gesamt.setSpacing(12)
        self.titel = label("Projekt & Dateien", "h1")
        self.b_dateimanager = knopf("📂 Im Dateimanager öffnen", klick=self._dateimanager)
        self.b_papierkorb = knopf("🗑 Papierkorb", klick=lambda: self.window().papierkorb_zeigen())
        from app.ui import hovercard
        hovercard.karte(self.b_papierkorb, "Papierkorb", "Alles, was du gelöscht hast. Dort holst du es zurück oder löschst es endgültig.")
        gesamt.addWidget(zeile(self.titel, "|", self.b_papierkorb, self.b_dateimanager))
        self.einleitung = label("", "dim", wort=True)
        gesamt.addWidget(self.einleitung)
        raster = QHBoxLayout()
        raster.setSpacing(12)
        gesamt.addLayout(raster, 1)
        links, rechts = QVBoxLayout(), QVBoxLayout()
        links.setSpacing(12)
        rechts.setSpacing(12)
        raster.addLayout(links, 1)
        raster.addLayout(rechts, 1)

        # links: Ordnerbaum als echter Baum
        bk = karte()
        bk.layout().addWidget(h3("So ist dein Projektordner aufgebaut"))
        bk.layout().addWidget(label("Alles sind normale Dateien und Ordner – lesbar für dich und jede KI. Doppelklick öffnet im Dateimanager, Rechtsklick legt in den Papierkorb.", "klein", wort=True))
        self.baum = QTreeWidget()
        self.baum.setColumnCount(2)
        self.baum.setHeaderLabels(["Ordner / Datei", "Wozu?"])
        self.baum.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.baum.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.baum.setIndentation(16)
        self.baum.setMinimumHeight(380)
        self.baum.itemDoubleClicked.connect(lambda it, _: self._dateimanager(it))
        self.baum.setContextMenuPolicy(Qt.CustomContextMenu)
        self.baum.customContextMenuRequested.connect(self._menue)
        bk.layout().addWidget(self.baum, 1)
        links.addWidget(bk, 1)

        # rechts: Spielprojekt
        self.verbindung = QVBoxLayout()
        self.verbindung.setSpacing(8)
        rechts.addLayout(self.verbindung)

        self.bestand_karte = karte()
        bk2 = self.bestand_karte
        self.bestand_titel = h2("Bestand aus dem Spiel übernehmen")
        bk2.layout().addWidget(self.bestand_titel)
        bk2.layout().addWidget(label("Hast du schon halbfertige 3D-Modelle (GLB) in deinem Spiel? Hier holst du eine Kopie ins Programm, "
                                     "um sie nachzubearbeiten. Das Original im Spiel bleibt unangetastet.", "klein", wort=True))
        self.tab = QTableWidget(0, 3)
        self.tab.setHorizontalHeaderLabels(["", "Datei im Spiel", "Größe"])
        self.tab.verticalHeader().hide()
        self.tab.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tab.setColumnWidth(0, 30)
        self.tab.setMinimumHeight(170)
        self.tab.setSelectionMode(QTableWidget.NoSelection)
        bk2.layout().addWidget(self.tab)
        self.ziel_bereich = QComboBox()
        self.ziel_bereich.setEditable(True)
        self.ziel_bereich.setEditText("Bestand")
        self.b_uebernehmen = knopf("Ausgewählte übernehmen", "primaer", self._uebernehmen)
        bk2.layout().addWidget(zeile(label("in Gruppe", "dim"), self.ziel_bereich, self.b_uebernehmen, "|"))
        self.bestand_status = label("", "dim", wort=True)
        bk2.layout().addWidget(self.bestand_status)
        rechts.addWidget(bk2)

        from app.ui.pakete_karte import PaketKarte        # PK1: Lieferungen als ZIP-Paket exportieren/prüfen
        self.pakete = PaketKarte(kontext)
        rechts.addWidget(self.pakete.rahmen)

        nk = karte()
        nk.layout().addWidget(h3("Neues Projekt"))
        nk.layout().addWidget(label("Ein Projekt ist ein Ordner für alle Modelle eines Spiels oder Vorhabens.", "klein", wort=True))
        self.n_name = QLineEdit()
        self.n_name.setPlaceholderText("Name, z. B. Mein Spiel")
        self.n_engine = QComboBox()
        for t, e in ENGINES:
            self.n_engine.addItem(t, e)
        self.n_ordner = QLineEdit()
        self.n_ordner.setPlaceholderText("Spielordner (kannst du auch später verbinden)")
        self.n_status = label("", "dim", wort=True)
        nk.layout().addWidget(zeile(self.n_name, self.n_engine, knopf("Anlegen", "primaer", self._anlegen)))
        nk.layout().addWidget(zeile(self.n_ordner, knopf("Ordner wählen …", klick=self._ordner_fuer_neu)))
        nk.layout().addWidget(self.n_status)
        rechts.addWidget(nk)
        rechts.addStretch(1)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        kontext.daten_geaendert.connect(self.neu)
        self.neu()

    def meldungs_zeile(self):
        """Kurzmeldungen erscheinen in der Titelzeile, frei zwischen Titel und Knöpfen."""
        z = self.titel.parentWidget()
        return z, z.rect()

    # ---------- Anzeige ----------
    def neu(self, *_):
        k = self.kontext
        pd = kern.projekt_dir(k.projekt) if k.projekt else None
        prof = kern.wert("projekte.lade", k.projekt, standard={}) if k.projekt else {}
        pr, ein = prof.get("projekt", {}), prof.get("einheiten", {})
        sv = kern.wert("projekte.spiel_verbindung", k.projekt, standard={}) if k.projekt else {}
        self._sv = sv
        spiel = sv.get("spielordner", "") if sv.get("art") == "ordner" else ""
        self.titel.setText(f"Projekt & Dateien – {k.projekt_name()}" if k.projekt else "Projekt & Dateien")
        self.b_dateimanager.setEnabled(bool(pd))
        if not k.projekt:
            self.einleitung.setText("Hier verbindest du Knet-O-MatI mit deinem Spielprojekt und siehst, wo deine Dateien liegen. "
                                    "Noch gibt es kein Projekt: Lege unten rechts eins an oder zieh in der Werkstatt ein Bild hinein.")
        elif sv.get("art") == "session":
            self.einleitung.setText("Hier verbindest du Knet-O-MatI mit deinem Spielprojekt. Dieses Projekt ist mit der "
                                    f"{sv.get('kurz', 'Spiel-Session')} verbunden. " + sv.get("erklaerung", ""))
        elif spiel:
            self.einleitung.setText("Hier verbindest du Knet-O-MatI mit deinem Spielprojekt. Das Programm liest in deinem Spielordner nur mit "
                                    "(zum Übernehmen von Bestand) und schreibt nie hinein. Fertige, abgenommene Modelle legt es im Ordner "
                                    "„lieferungen“ bereit – von dort holt sie dein Spiel oder deine KI-Session ab.")
        else:
            self.einleitung.setText("Hier verbindest du Knet-O-MatI mit deinem Spielprojekt. Dieses Projekt ist noch mit keinem Spiel verbunden – "
                                    "das ist völlig in Ordnung, z. B. bei Schnelltests. Fertige Modelle speicherst du dann direkt in der "
                                    "3D-Ansicht (Ergebnis ansehen & entscheiden → „Modell speichern unter …“).")
        self._baum_fuellen(pd)
        self._verbindung_zeigen(k.projekt, pr, ein, spiel, sv)
        self.ziel_bereich.clear()
        self.ziel_bereich.addItem("Bestand")
        for b in k.baum().get("bereiche", []):
            self.ziel_bereich.addItem(b["name"], b["id"])
        self.bestand_karte.setVisible(bool(spiel))           # nur bei Spielordner; eine Spiel-Session liest nie dort
        self.bestand_laden()
        self.pakete.neu()

    def _baum_fuellen(self, wurzel: Path | None, tiefe=3):
        self.baum.clear()
        if wurzel is None or not wurzel.is_dir():
            leer = QTreeWidgetItem(["Noch kein Projekt", ""])
            leer.setFlags(Qt.NoItemFlags)
            self.baum.addTopLevelItem(leer)
            return

        def lauf(eltern, p: Path, t: int):
            try:
                eintraege = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name))
            except OSError:
                return
            eintraege = [e for e in eintraege if not e.name.startswith(".")]
            for e in eintraege[:40]:
                it = QTreeWidgetItem(eltern, [("📁 " if e.is_dir() else "📄 ") + e.name, KOMMENTAR.get(e.name, "")])
                it.setData(0, Qt.UserRole, str(e))
                it.setForeground(1, QColor(FARBEN["dim"]))
                if e.is_dir() and t > 1 and e.name != "vorschau":
                    lauf(it, e, t - 1)
            if len(eintraege) > 40:
                QTreeWidgetItem(eltern, [f"… und {len(eintraege) - 40} weitere", ""])
        top = QTreeWidgetItem(self.baum, [f"📂 {wurzel.name}", "Dein Projektordner"])
        top.setData(0, Qt.UserRole, str(wurzel))
        lauf(top, wurzel, tiefe)
        top.setExpanded(True)
        for i in range(top.childCount()):
            if top.child(i).text(0).endswith(("eingang", "lieferungen", "bereiche")):
                top.child(i).setExpanded(True)

    def _verbindung_zeigen(self, projekt, pr, ein, spiel, sv=None):
        """Eine Karte „Verbindung zum Spiel“: Status (aus projekte.spiel_verbindung), Auswahl Spielordner / Spiel-Session."""
        leeren(self.verbindung)
        self.art_wahl = self.s_name = self.s_adresse = self.verbindung_status = None
        if not projekt:
            return
        sv = sv or {}
        art = sv.get("art", "keine")
        v = karte()
        v.titel = h2("Verbunden mit deinem Spielprojekt" if sv.get("verbunden") else "Kein Spielprojekt verbunden")
        v.layout().addWidget(v.titel)
        self.verbindung_status = label(sv.get("text", ""), "ok" if sv.get("verbunden") else "dim", wort=True)
        v.layout().addWidget(self.verbindung_status)
        self.art_wahl = QComboBox()
        self.art_wahl.addItem("Spielordner", "ordner")
        self.art_wahl.addItem("Spiel-Session (Lieferung als Paket)", "session")
        self.art_wahl.setCurrentIndex(1 if art == "session" else 0)
        v.layout().addWidget(zeile(label("Verbindungsart", "dim"), self.art_wahl, "|"))

        # --- Spielordner (bisheriger Weg, nur lesen)
        ow = QWidget()
        ol = QVBoxLayout(ow)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(6)
        if spiel:
            for a, b, rolle in (("Spielordner (nur lesen)", spiel, None),
                                ("Engine / Einheiten", f"{pr.get('engine', '–')} · {ein.get('laenge', 'm')} · {ein.get('oben', '+Y')} oben", None),
                                ("Schreibt ins Spiel?", "nie – nur bereitstellen ✓", "ok")):
                val = label(str(b), rolle, wort=True)
                val.setAlignment(Qt.AlignRight)
                ol.addWidget(zeile(label(a, "dim"), "|", val))
            ol.addWidget(zeile(knopf("✎ Anderen Ordner wählen …", klick=self._spielordner_waehlen),
                               knopf("🔍 Neu einlesen", klick=self.bestand_laden),
                               knopf("Verbindung lösen", "gefahr", self._spielordner_loesen), "|"))
        else:
            ol.addWidget(label("Knet-O-MatI liest im Spielordner nur mit (zum Übernehmen vorhandener Modelle) und schreibt nie "
                               "hinein. " + ("" if art == "session" else sv.get("erklaerung", "")), "klein", wort=True))
            ol.addWidget(zeile(knopf("Spielordner wählen …", "primaer", self._spielordner_waehlen), "|"))

        # --- Spiel-Session (Lieferung als ZIP-Paket)
        sw = QWidget()
        sl = QVBoxLayout(sw)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        sl.addWidget(label("Eine eigene KI-Session des Spiels holt fertige Modelle ab. Knet-O-MatI fasst den Spielordner nicht an; "
                           "die Spiel-Session holt fertige Pakete aus ‚Lieferungen‘ ab und meldet sich per Nachricht.",
                           "klein", wort=True))
        self.s_name = QLineEdit(sv.get("name", "") if art == "session" else "")
        self.s_name.setPlaceholderText("Name des Spiels")
        self.s_adresse = QLineEdit(sv.get("adresse", "") if art == "session" else "")
        self.s_adresse.setPlaceholderText("Adresse der Spiel-Session (für Nachrichten zwischen den KI-Sitzungen)")
        sl.addWidget(zeile(label("Name", "dim"), self.s_name))
        sl.addWidget(zeile(label("Adresse", "dim"), self.s_adresse))
        lief = label("lieferungen/ im Projektordner – ZIP-Paket mit paket.json", "ok" if art == "session" else None, wort=True)
        lief.setAlignment(Qt.AlignRight)
        sl.addWidget(zeile(label("Lieferung", "dim"), "|", lief))
        self.b_lieferordner = knopf("📂 Lieferordner öffnen", klick=self._lieferordner)
        knoepfe = [knopf("✓ Session-Verbindung speichern" if art != "session" else "✓ Änderungen speichern", "primaer",
                         self._session_speichern), self.b_lieferordner]
        if art == "session":
            knoepfe.append(knopf("Verbindung lösen", "gefahr", self._verbindung_loesen))
        sl.addWidget(zeile(*knoepfe, "|"))

        def umschalten(_=None):
            s = self.art_wahl.currentData() == "session"
            sw.setVisible(s)
            ow.setVisible(not s)
        self.art_wahl.currentIndexChanged.connect(umschalten)
        v.layout().addWidget(ow)
        v.layout().addWidget(sw)
        umschalten()
        self.verbindung.addWidget(v)

    # ---------- Spiel-Session ----------
    def _session_speichern(self) -> bool:
        k = self.kontext
        if not k.projekt or self.s_name is None:
            return False
        ok, w = kern.rufe("projekte.spiel_verbindung_setzen", k.projekt, "session",
                          self.s_name.text().strip(), self.s_adresse.text().strip())
        if not ok:
            k.meldung.emit("Verbindung nicht gespeichert: " + str(w))
            return False
        k.meldung.emit("Mit der Spiel-Session verbunden – Lieferung als ZIP-Paket.")
        k.aktualisieren()
        return True

    def _verbindung_loesen(self) -> bool:
        k = self.kontext
        if not k.projekt:
            return False
        ok, w = kern.rufe("projekte.spiel_verbindung_setzen", k.projekt, "keine")
        k.meldung.emit("Verbindung zum Spiel gelöst." if ok else "Nicht gelöst: " + str(w))
        k.aktualisieren()
        return bool(ok)

    def _lieferordner(self):
        pd = kern.projekt_dir(self.kontext.projekt) if self.kontext.projekt else None
        if pd:
            (pd / "lieferungen").mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pd / "lieferungen")))

    # ---------- Spielordner ----------
    def _spielordner_waehlen(self):
        start = kern.wert("projekte.lade", self.kontext.projekt, standard={}).get("projekt", {}).get("spielordner") or str(Path.home())
        ordner = QFileDialog.getExistingDirectory(self, "Spielordner wählen", start)
        if ordner:
            self._spielordner_setzen(ordner)

    def _spielordner_setzen(self, ordner) -> bool:
        k = self.kontext
        if not k.projekt:
            return False
        ok, w = kern.rufe("projekte.spielordner_setzen", k.projekt, ordner or None)
        if not ok:
            k.meldung.emit("Spielordner nicht gesetzt: " + str(w))
            return False
        k.meldung.emit("Spielordner verbunden." if ordner else "Verbindung zum Spielordner gelöst.")
        k.aktualisieren()
        return True

    def _spielordner_loesen(self):
        self._spielordner_setzen(None)

    def _ordner_fuer_neu(self):
        ordner = QFileDialog.getExistingDirectory(self, "Spielordner wählen", str(Path.home()))
        if ordner:
            self.n_ordner.setText(ordner)

    def bestand_laden(self):
        k = self.kontext
        self.tab.setRowCount(0)
        self._bestand = []
        if not k.projekt:
            self.bestand_titel.setText("Bestand aus dem Spiel übernehmen")
            return
        ok, liste = kern.rufe("bestand.scannen", k.projekt)
        liste = liste if ok else []
        self._bestand = liste
        wurzel = kern.wert("projekte.spiel_verbindung", k.projekt, standard={}).get("spielordner", "")
        self.bestand_titel.setText(f"Bestand aus dem Spiel übernehmen · {len(liste)} GLB gefunden")
        self.bestand_status.setText("")
        self.tab.setRowCount(len(liste))
        for i, e in enumerate(liste):
            c = QCheckBox()
            self.tab.setCellWidget(i, 0, c)
            try:
                name = str(Path(e["pfad"]).relative_to(wurzel))
            except ValueError:
                name = e["pfad"]
            self.tab.setItem(i, 1, QTableWidgetItem(name))
            self.tab.setItem(i, 2, QTableWidgetItem(f"{e['groesse'] / 1024:.0f} KB"))
        self.b_uebernehmen.setEnabled(bool(liste))

    def _uebernehmen(self):
        k = self.kontext
        gew = [self._bestand[i]["pfad"] for i in range(self.tab.rowCount()) if self.tab.cellWidget(i, 0).isChecked()]
        if not gew:
            self.bestand_status.setText("Bitte erst Dateien ankreuzen.")
            return
        bid = self.ziel_bereich.currentData() or None
        if not bid:
            ok, bid = kern.rufe("projekte.bereich_anlegen", k.projekt, self.ziel_bereich.currentText().strip() or "Bestand")
            if not ok:
                self.bestand_status.setText(str(bid))
                return

        def arbeit():
            return [kern.rufe("bestand.uebernehmen", k.projekt, bid, p) for p in gew]

        def fertig(ok, res):
            if ok:
                n = sum(1 for o, _ in res if o)
                fehler = [str(w) for o, w in res if not o]
                self.bestand_status.setText(f"{n} übernommen" + (f"; Fehler: {fehler[0]}" if fehler else "."))
            else:
                self.bestand_status.setText(str(res))
            k.aktualisieren()
        self.hg.starte(arbeit, fertig=fertig)

    def menue_fuer(self, item) -> QMenu | None:
        """Rechtsklick: im Dateimanager öffnen – und bei Projekt, Bereich, Modell oder Version „In den Papierkorb …“."""
        from app.ui import papierkorb
        if item is None or not item.data(0, Qt.UserRole):
            return None
        m = QMenu()                    # ohne Eltern: lebt nur so lange wie der Rechtsklick (sauberer Abbau)
        m.addAction("📂  Im Dateimanager zeigen").triggered.connect(lambda: self._dateimanager(item))
        p = Path(item.data(0, Qt.UserRole))
        if p.parent.name == "lieferungen" and (p.is_dir() or p.suffix == ".zip") and "_v" in p.name:   # PK1
            name = p.stem if p.suffix == ".zip" else p.name
            m.addAction("📦  Als Paket exportieren …").triggered.connect(lambda: self.pakete.exportieren([name], False))
            if p.suffix == ".zip":
                m.addAction("🔍  Paket prüfen").triggered.connect(lambda: self.pakete.pruefen(str(p)))
        ziel = papierkorb.ziel_aus_pfad(self.kontext.projekt, item.data(0, Qt.UserRole)) if self.kontext.projekt else None
        if ziel is not None:
            m.addSeparator()
            art = "Version" if "version" in ziel else "Modell" if "modell" in ziel else "Bereich" if "bereich" in ziel else "Projekt"
            papierkorb.menue_eintrag(m, self.window(), self.kontext, self.kontext.projekt, ziel.get("bereich"), ziel.get("modell"),
                                     ziel.get("version"), text=f"{art} in den Papierkorb …")
        return m

    def _menue(self, pos):
        m = self.menue_fuer(self.baum.itemAt(pos))
        if m is not None:
            m.exec(self.baum.viewport().mapToGlobal(pos))

    def _dateimanager(self, item=None):
        pfad = None
        if item is None or not hasattr(item, "data"):
            item = self.baum.currentItem()
        if item is not None and item.data(0, Qt.UserRole):
            pfad = Path(item.data(0, Qt.UserRole))
            pfad = pfad if pfad.is_dir() else pfad.parent
        if pfad is None:
            pfad = kern.projekt_dir(self.kontext.projekt)
        if pfad:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pfad)))

    def _anlegen(self):
        name = self.n_name.text().strip()
        if not name:
            self.n_status.setText("Bitte einen Namen eingeben.")
            return
        ok, p = kern.rufe("projekte.anlegen", name, self.n_engine.currentData(), self.n_ordner.text().strip() or None)
        if not ok:
            self.n_status.setText(str(p))
            return
        self.n_name.clear()
        self.n_status.setText(f"Projekt „{name}“ angelegt.")
        self.kontext.aktualisieren()
        self.kontext.setze_projekt(p["id"])
