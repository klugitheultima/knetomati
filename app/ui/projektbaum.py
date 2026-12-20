"""Projektbaum links: Projekt -> Bereich -> Modell (mit Status), plus Eingang zum Hineinziehen."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget

from app import kern
from app.theme import status_klasse
from app.ui.deko import male_flaeche
from app.ui.bausteine import Ablage, h3, label

ROLLE = Qt.UserRole


class Projektbaum(QWidget):
    dateien = Signal(list)
    modell_geklickt = Signal(str, str, object)      # nach dem Klick auf ein Modell (Bereich, Modell, Version)
    modell_doppelt = Signal(str, str, object)       # nach dem Doppelklick auf ein Modell

    def __init__(self, kontext):
        super().__init__()
        self.kontext = kontext
        self.setFixedWidth(242)
        self.setProperty("rolle", "seite")
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 16, 16, 18)
        self.baum = QTreeWidget()
        self.baum.setHeaderHidden(True)
        self.baum.setIndentation(14)
        self.baum.setAcceptDrops(True)
        self.baum.itemClicked.connect(self._klick)
        self.baum.itemDoubleClicked.connect(self._doppelklick)
        l.addWidget(self.baum, 1)
        l.addWidget(h3("Eingang"))
        self.ablage = Ablage("Bilder, STL, OBJ, GLB, .blend<br>hierher ziehen")
        self.ablage.dateien.connect(self.dateien)
        l.addWidget(self.ablage)
        kontext.daten_geaendert.connect(self.neu)
        kontext.auswahl_geaendert.connect(self._auswahl_folgen)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        self.neu()

    def paintEvent(self, _):
        male_flaeche(self, "seite")

    def neu(self, *_):
        k = self.kontext
        self.baum.blockSignals(True)
        self.baum.clear()
        projekte = kern.wert("projekte.liste", standard=[])
        waehlen = None
        for p in projekte:
            wurzel = QTreeWidgetItem([p["name"]])
            f = wurzel.font(0)
            f.setBold(True)
            wurzel.setFont(0, f)
            wurzel.setData(0, ROLLE, ("projekt", p["id"]))
            self.baum.addTopLevelItem(wurzel)
            if p["id"] != k.projekt:
                continue
            for b in k.baum().get("bereiche", []):
                bi = QTreeWidgetItem([f"🧱 {b['name']}"])
                bi.setData(0, ROLLE, ("bereich", b["id"]))
                wurzel.addChild(bi)
                for m in b["modelle"]:
                    mi = QTreeWidgetItem([""])
                    mi.setData(0, ROLLE, ("modell", b["id"], m["id"], (m.get("versionen") or [None])[-1]))
                    bi.addChild(mi)
                    text, farbe = status_klasse(m.get("status", ""))
                    w = QWidget()
                    h = QHBoxLayout(w)
                    h.setContentsMargins(0, 0, 4, 0)
                    h.addWidget(label(m["name"]))
                    h.addStretch(1)
                    st = QLabel(text)
                    st.setProperty("rolle", "statusetikett")
                    st.setProperty("st", farbe)
                    h.addWidget(st)
                    w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                    self.baum.setItemWidget(mi, 0, w)
                    if k.modell == m["id"] and k.bereich == b["id"]:
                        waehlen = mi
                bi.setExpanded(True)
            wurzel.setExpanded(True)
        if not projekte:
            leer = QTreeWidgetItem(["Noch keine Projekte"])
            leer.setFlags(Qt.NoItemFlags)
            self.baum.addTopLevelItem(leer)
        if waehlen:
            self.baum.setCurrentItem(waehlen)
        self.baum.blockSignals(False)

    def _auswahl_folgen(self):
        """Hebt im Baum das Modell hervor, das gerade gewählt ist (auch wenn die Auswahl woanders wechselt, z. B. beim Weiterspringen in 3D)."""
        k = self.kontext
        self.baum.blockSignals(True)
        it = QTreeWidgetItemIterator(self.baum)
        while it.value():
            d = it.value().data(0, ROLLE)
            if d and d[0] == "modell" and d[1] == k.bereich and d[2] == k.modell:
                self.baum.setCurrentItem(it.value())
                break
            it += 1
        self.baum.blockSignals(False)

    def _klick(self, item, _):
        d = item.data(0, ROLLE)
        if not d:
            return
        if d[0] == "projekt":
            self.kontext.setze_projekt(d[1])
            self.kontext.aktualisieren()
        elif d[0] == "modell":
            self.kontext.waehle(d[1], d[2], d[3])
            self.modell_geklickt.emit(d[1], d[2], d[3])
        elif d[0] == "bereich":
            self.kontext.waehle(d[1], "", None)

    def _doppelklick(self, item, _):
        d = item.data(0, ROLLE)
        if d and d[0] == "modell":
            self.kontext.waehle(d[1], d[2], d[3])
            self.modell_doppelt.emit(d[1], d[2], d[3])

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        pf = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if pf:
            self.dateien.emit(pf)
