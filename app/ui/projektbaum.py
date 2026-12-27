"""Projektbaum links: Projekt -> Bereich -> Modell (mit Status), plus Eingang zum Hineinziehen."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPolygonF
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QSizePolicy, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget

from app import kern
from app.ui import entscheidung
from app.theme import STATUS, status_art
from app.ui.deko import male_flaeche
from app.ui.bausteine import Ablage, h3, label

ROLLE = Qt.UserRole


class _Baum(QTreeWidget):
    """Baum ohne Markierungsfläche links vom Eintrag: Qt füllt dort sonst einen Block in Auswahlfarbe.
    Die Zeile wird nur ab dem Eintrag gezeichnet, den Auf-/Zu-Pfeil malen wir selbst."""

    PFEIL = QColor("#8fe9ff")

    def drawRow(self, painter, option, index):
        x0 = self.visualRect(index).x()
        r = option.rect
        painter.save()
        painter.setClipRect(QRect(x0, r.y(), max(0, r.right() - x0 + 1), r.height()))
        super().drawRow(painter, option, index)
        painter.restore()
        if not self.model().hasChildren(index):
            return
        cx, cy, g = x0 - self.indentation() / 2 - 1, r.center().y() + 0.5, 3.5
        if self.isExpanded(index):
            pkt = [QPointF(cx - g, cy - g / 2), QPointF(cx + g, cy - g / 2), QPointF(cx, cy + g / 1.2)]
        else:
            pkt = [QPointF(cx - g / 2, cy - g), QPointF(cx - g / 2, cy + g), QPointF(cx + g / 1.2, cy)]
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.PFEIL)
        painter.drawPolygon(QPolygonF(pkt))
        painter.restore()


class _Name(QLabel):
    """Einzeilige Beschriftung, die bei Platzmangel mit „…“ gekürzt wird (der volle Text steht im Tooltip des Eintrags)."""

    def __init__(self, text: str):
        super().__init__(text)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def minimumSizeHint(self):
        return QSize(20, super().minimumSizeHint().height())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft,
                   self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width()))


class Projektbaum(QWidget):
    dateien = Signal(list)
    modell_geklickt = Signal(str, str, object)      # nach dem Klick auf ein Modell (Bereich, Modell, Version)
    modell_doppelt = Signal(str, str, object)       # nach dem Doppelklick auf ein Modell
    von_aussen = Signal()                           # auf der Platte hat sich etwas geändert (KI/MCP, anderer Worker) – Baum ist neu

    PRUEF_MS = 3000                                 # so oft wird die Platte auf neue Bereiche/Modelle/Versionen geprüft

    def __init__(self, kontext):
        super().__init__()
        self.kontext = kontext
        self.setFixedWidth(242)
        self.setProperty("rolle", "seite")
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 16, 16, 18)
        self.baum = _Baum()
        self.baum.setHeaderHidden(True)
        self.baum.setIndentation(14)
        self.baum.setAcceptDrops(True)
        self.baum.itemClicked.connect(self._klick)
        self.baum.itemDoubleClicked.connect(self._doppelklick)
        self.baum.setContextMenuPolicy(Qt.CustomContextMenu)
        self.baum.customContextMenuRequested.connect(self._menue)
        from app.ui import chat_kontext                 # CH1: Modelle in den schwebenden Chat ziehen
        chat_kontext.ziehbar(self.baum, self._chat_chips)
        self._auf: set = set()      # aufgeklappte Projekte
        self._zu: set = set()       # bewusst zugeklappte Projekte/Bereiche
        self.baum.itemExpanded.connect(lambda it: self._auf_zu(it, True))
        self.baum.itemCollapsed.connect(lambda it: self._auf_zu(it, False))
        l.addWidget(self.baum, 1)
        l.addWidget(h3("Eingang"))
        self.ablage = Ablage("Bilder, STL, OBJ, GLB, .blend<br>hierher ziehen")
        self.ablage.dateien.connect(self.dateien)
        l.addWidget(self.ablage)
        kontext.daten_geaendert.connect(self.neu)
        kontext.auswahl_geaendert.connect(self._auswahl_folgen)
        kontext.projekt_geaendert.connect(lambda _: self.neu())
        # Änderungen von außen nachladen: alle paar Sekunden und sobald das Fenster wieder den Fokus bekommt.
        # (Früher las der Baum nur bei Änderungen aus der Oberfläche neu – von der KI angelegte Bereiche fehlten bis zum Neustart.)
        self._stand = None
        self._wacht = QTimer(self)
        self._wacht.setInterval(self.PRUEF_MS)
        self._wacht.timeout.connect(self.pruefe_platte)
        self._wacht.start()
        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._app_zustand)
        self.neu()

    @staticmethod
    def _chat_chips(it) -> list[dict]:
        """CH1: Kontext-Chip eines Modell-Eintrags (für den schwebenden Chat); andere Einträge sind nicht ziehbar."""
        d = it.data(0, ROLLE)
        if not d or d[0] != "modell":
            return []
        c = {"art": "version" if d[3] is not None else "modell", "bereich": d[1], "modell": d[2], "titel": d[2]}
        if d[3] is not None:
            c["version"] = d[3]
        if d[4]:
            c["projekt"] = d[4]
        return [c]

    def _app_zustand(self, zustand):
        if zustand == Qt.ApplicationActive:          # zurück ins Fenster: sofort nachsehen
            self.pruefe_platte()

    def _plattenstand(self):
        return kern.wert("projekte.stand", standard=None)

    def pruefe_platte(self) -> bool:
        """Liest den Baum neu, wenn sich auf der Platte etwas geändert hat. Rückgabe: ob neu geladen wurde."""
        st = self._plattenstand()
        if st is None or st == self._stand:
            return False
        self.neu()
        self.von_aussen.emit()
        return True

    def paintEvent(self, _):
        male_flaeche(self, "seite")

    def neu(self, *_):
        k = self.kontext
        self._stand = self._plattenstand()
        rollen = self.baum.verticalScrollBar().value()      # Neuaufbau soll nicht nach oben springen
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
            wurzel.setToolTip(0, f"Projekt: {p['name']}")
            self.baum.addTopLevelItem(wurzel)
            pid = p["id"]
            aktiv = pid == k.projekt
            if aktiv and ("p", pid) not in self._zu:
                self._auf.add(("p", pid))             # das gewählte Projekt ist anfangs offen
            baum = k.baum() if aktiv else kern.wert("projekte.baum", pid, standard={"bereiche": []})
            vorab = kern.wert("lieferung.vorab_modelle", pid, standard={}) or {}     # VL1: Spiel hat eine Vorabfassung
            geparkt = kern.wert("auftraege.geparkte_modelle", pid, standard={}) or {}  # PK1: zur Seite gelegt
            for b in baum.get("bereiche", []):
                bi = QTreeWidgetItem([f"🧱 {b['name']}"])
                bi.setData(0, ROLLE, ("bereich", b["id"], pid))
                bi.setToolTip(0, f"Bereich: {b['name']}")
                wurzel.addChild(bi)
                for m in b["modelle"]:
                    mi = QTreeWidgetItem([""])
                    mi.setData(0, ROLLE, ("modell", b["id"], m["id"], (m.get("versionen") or [None])[-1], pid))
                    bi.addChild(mi)
                    mi.setSizeHint(0, QSize(0, 50))
                    gp = kern.wert("auftraege.modell_geparkt", pid, b["id"], m["id"], geparkt, standard=None) \
                        if geparkt else None
                    art = "geparkt" if gp else status_art(m.get("status", ""))
                    farbe = STATUS[art]["farbe"]
                    ok_, md_ = kern.rufe("projekte.modell_pfad", pid, b["id"], m["id"])
                    offen = entscheidung.offene_anmerkungen(md_) if ok_ else []
                    # Zwei Zeilen statt Etiketten: oben der Name (ganze Breite, zu lang = „…“), darunter Status in Worten
                    w = QWidget()
                    v = QVBoxLayout(w)
                    v.setContentsMargins(2, 4, 6, 4)
                    v.setSpacing(0)
                    v.addWidget(_Name(m["name"]))
                    unter = f"{STATUS[art]['symbol']} {STATUS[art]['text']}"
                    vb = vorab.get(m["id"])
                    if vb and art != "vorab":                   # z. B. neue Version wartet: Spiel hat noch die Vorabfassung
                        unter += f"  ·  🔄 Spiel hat v{vb['version']} (vorab)"
                    if offen:                                   # gespeicherte Wünsche, die noch niemand abgeholt hat
                        unter += f"  ·  ✎ {len(offen)} {'Wunsch' if len(offen) == 1 else 'Wünsche'} offen"
                    st = _Name(unter)
                    st.setProperty("rolle", "statuszeile")
                    st.setStyleSheet(f"color: {QColor(farbe).lighter(125).name()}; font-size: 13px;")
                    v.addWidget(st)
                    tip = f"{m['name']}\nStatus: {STATUS[art]['text']}"
                    if gp:
                        tip += ("\n🅿️ Geparkt: Du hast das Modell zur Seite gelegt – niemand bearbeitet es. Zurückholen in "
                                "der Auftragstafel („▶ Weiterarbeiten“).")
                    if vb:
                        tip += (f"\n🔄 Vorab geliefert: Das Spiel hat v{vb['version']} als vorläufige Fassung, "
                                "die Arbeit am Modell geht weiter.")
                    if offen:
                        tip += ("\n" + entscheidung.anmerkungs_chip(len(offen)) + ": Du hast Wünsche notiert, aber noch nicht „Nachbessern“ "
                                "geklickt. Sie stehen in „Entscheiden“ und in der 3D-Ansicht.")
                    mi.setToolTip(0, tip)
                    w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                    self.baum.setItemWidget(mi, 0, w)
                    if aktiv and k.modell == m["id"] and k.bereich == b["id"]:
                        waehlen = mi
                bi.setExpanded(("b", pid, b["id"]) not in self._zu)
            wurzel.setExpanded(("p", pid) in self._auf)
        if not projekte:
            leer = QTreeWidgetItem(["Noch keine Projekte"])
            leer.setFlags(Qt.NoItemFlags)
            self.baum.addTopLevelItem(leer)
        if waehlen:
            self.baum.setCurrentItem(waehlen)
        self.baum.verticalScrollBar().setValue(rollen)
        self.baum.blockSignals(False)

    def _auswahl_folgen(self):
        """Hebt im Baum das Modell hervor, das gerade gewählt ist (auch wenn die Auswahl woanders wechselt, z. B. beim Weiterspringen in 3D)."""
        k = self.kontext
        self.baum.blockSignals(True)
        it = QTreeWidgetItemIterator(self.baum)
        while it.value():
            d = it.value().data(0, ROLLE)
            if d and d[0] == "modell" and d[4] == k.projekt and d[1] == k.bereich and d[2] == k.modell:
                self.baum.setCurrentItem(it.value())
                break
            it += 1
        self.baum.blockSignals(False)

    def _klick(self, item, _):
        d = item.data(0, ROLLE)
        if not d:
            return
        if d[0] == "projekt":
            self._auf.add(("p", d[1]))
            self._zu.discard(("p", d[1]))
            self.kontext.setze_projekt(d[1])
            self.kontext.aktualisieren()
        elif d[0] == "modell":
            self._projekt_folgen(d[4])
            self.kontext.waehle(d[1], d[2], d[3])
            self.modell_geklickt.emit(d[1], d[2], d[3])
        elif d[0] == "bereich":
            self._projekt_folgen(d[2])
            self.kontext.waehle(d[1], "", None)

    def _projekt_folgen(self, pid):
        """Klick in einem anderen (aufgeklappten) Projekt: erst dieses Projekt wählen."""
        if pid and pid != self.kontext.projekt:
            self.kontext.setze_projekt(pid)

    def _auf_zu(self, item, offen: bool):
        """Merkt sich, was Timo auf- oder zugeklappt hat – mehrere Projekte dürfen gleichzeitig offen sein."""
        d = item.data(0, ROLLE)
        if not d or d[0] not in ("projekt", "bereich"):
            return
        key = ("p", d[1]) if d[0] == "projekt" else ("b", d[2], d[1])
        if offen:
            self._auf.add(key)
            self._zu.discard(key)
        else:
            self._zu.add(key)
            self._auf.discard(key)

    def _doppelklick(self, item, _):
        d = item.data(0, ROLLE)
        if d and d[0] == "modell":
            self._projekt_folgen(d[4])
            self.kontext.waehle(d[1], d[2], d[3])
            self.modell_doppelt.emit(d[1], d[2], d[3])

    def menue_fuer(self, item) -> QMenu | None:
        """Rechtsklick-Menü für einen Eintrag (Projekt, Bereich, Modell – bei Modellen auch einzelne Versionen)."""
        from app.ui import papierkorb
        d = item.data(0, ROLLE) if item else None
        if not d:
            return None
        fenster, k = self.window(), self.kontext
        m = QMenu()                    # ohne Eltern: lebt nur so lange wie der Rechtsklick (sauberer Abbau)
        if d[0] == "projekt":
            papierkorb.menue_eintrag(m, fenster, k, d[1], text="Projekt in den Papierkorb …")
        elif d[0] == "bereich":
            papierkorb.menue_eintrag(m, fenster, k, d[2], d[1], text="Bereich in den Papierkorb …")
        elif d[0] == "modell":
            _, b, mid, _v, pid = d
            m.addAction("🧊  In 3D ansehen").triggered.connect(lambda: self._oeffnen(pid, b, mid, _v))
            m.addSeparator()
            papierkorb.menue_eintrag(m, fenster, k, pid, b, mid, text="Modell in den Papierkorb …")
            ok, md = kern.rufe("projekte.modell_pfad", pid, b, mid)
            vs = kern.wert("projekte.versionen_liste", md, standard=[]) if ok else []
            if len(vs) > 1:                      # eine Version allein löschen ergibt nur Sinn, wenn noch andere bleiben
                sub = m.addMenu("🕘  Nur eine Version in den Papierkorb")
                for n in reversed(vs):
                    papierkorb.menue_eintrag(sub, fenster, k, pid, b, mid, n, text=f"Version v{n} …")
        return m

    def _oeffnen(self, pid, bereich, modell, version):
        """Wie Doppelklick – aber ohne das Baum-Element festzuhalten (das wird beim Neuaufbau gelöscht)."""
        self._projekt_folgen(pid)
        self.kontext.waehle(bereich, modell, version)
        self.modell_doppelt.emit(bereich, modell, version)

    def _menue(self, pos):
        m = self.menue_fuer(self.baum.itemAt(pos))
        if m is not None:
            m.exec(self.baum.viewport().mapToGlobal(pos))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        pf = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if pf:
            self.dateien.emit(pf)
