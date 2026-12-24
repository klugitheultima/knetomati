"""Bildleiste über dem Editor: alle Bilder eines Modells als kleine Vorschauen – welches gerade im Editor ist, welches geknetet wird.

Ein Eintrag ist ein Bild aus den Eingaben (Quelle im Modell) oder ein Bild aus den Auftragsanhängen, das noch nicht
übernommen ist. Klick zeigt es im Editor, ← → blättert, Hineinziehen übernimmt. Ziehen geht in beide Richtungen:
Anhänge lassen sich aus der Leiste, der Anhangsliste und der Galerie in die Eingaben bzw. in den Editor ziehen.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QScrollArea, QVBoxLayout, QWidget

from app.ui.bausteine import eigenschaft, label

ANSICHTEN = {"vorn": "Vorn", "seite": "Seitlich", "hinten": "Hinten", "oben": "Oben", "unten": "Unten", "detail": "Detail"}
KANTE = 66


def mime_fuer(pfade) -> QMimeData:
    """Dateien als ganz normale Datei-Links (wie aus dem Dateimanager) – jedes Ablageziel versteht das."""
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(p)) for p in pfade])
    return m


def pfade_aus(mime) -> list[str]:
    return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()] if mime is not None and mime.hasUrls() else []


def ziehen_starten(quelle: QWidget, pfade, bild=None):
    """Startet das Ziehen von Dateien (Kopie, nie verschieben)."""
    d = QDrag(quelle)
    d.setMimeData(mime_fuer(pfade))
    if bild is not None and not bild.isNull():
        d.setPixmap(bild.scaled(QSize(72, 72), Qt.KeepAspectRatio, Qt.SmoothTransformation))
    d.exec(Qt.CopyAction)


class _Daumen(QFrame):
    """Ein Bild in der Leiste: Vorschau, Name, Kennzeichen (★ Hauptbild, Anhang, Ansicht)."""

    geklickt = Signal(str)
    menue = Signal(str, QPoint)

    def __init__(self, e: dict):
        from app.ui.anhaenge import vorschau
        super().__init__()
        self.e = e
        self.pfad = str(e["pfad"])
        self.setObjectName("bildleiste_daumen")
        self.setProperty("rolle", "daumen")
        self.setProperty("art", e.get("art", "quelle"))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedWidth(KANTE + 34)
        l = QVBoxLayout(self)
        l.setContentsMargins(5, 5, 5, 4)
        l.setSpacing(2)
        self.bild = QLabel()
        self.bild.setFixedSize(KANTE + 22, KANTE)
        self.bild.setAlignment(Qt.AlignCenter)
        self.bild.setProperty("rolle", "daumenbild")
        self._pm = vorschau(self.pfad, 2 * (KANTE + 20), 2 * KANTE)
        if self._pm is not None:                         # füllend, mittig beschnitten
            b, h = KANTE + 20, KANTE - 2
            pm = self._pm.scaled(QSize(b, h), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self.bild.setPixmap(pm.copy((pm.width() - b) // 2, (pm.height() - h) // 2, b, h))
        else:
            self.bild.setText("🖼️")
        l.addWidget(self.bild, 0, Qt.AlignHCenter)
        if e.get("haupt"):
            marke = "★ Hauptbild"
        elif e.get("art") == "anhang":
            marke = "Anhang"
        else:
            marke = ANSICHTEN.get(e.get("ansicht", ""), "")
        if e.get("haupt") and e.get("ansicht"):
            marke = "★ " + ANSICHTEN.get(e["ansicht"], e["ansicht"])
        self.marke = label(marke, "daumenmarke", haupt="true" if e.get("haupt") else "false")
        self.marke.setAlignment(Qt.AlignCenter)
        self.marke.setVisible(bool(marke))
        l.addWidget(self.marke)
        self.name = label("", "daumenname")
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setText(self.name.fontMetrics().elidedText(Path(self.pfad).name, Qt.ElideLeft, KANTE + 24))   # Ende zählt
        l.addWidget(self.name)
        tip = [Path(self.pfad).name]
        if e.get("haupt"):
            tip.append("★ Hauptbild – dieses Bild wird geknetet.")
        if e.get("art") == "anhang":
            tip.append("Aus dem Auftrag, noch nicht übernommen. Klick: im Editor ansehen (nichts wird kopiert).")
        tip.append("Klick: im Editor zeigen · ← → blättern · Rechtsklick: Hauptbild, Ansicht, groß ansehen")
        self.setToolTip("\n".join(tip))
        self._druck: QPoint | None = None

    def setze_gewaehlt(self, an: bool):
        eigenschaft(self, gewaehlt="true" if an else "false")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._druck = e.position().toPoint()
        elif e.button() == Qt.RightButton:
            self.menue.emit(self.pfad, e.globalPosition().toPoint())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._druck is not None and (e.position().toPoint() - self._druck).manhattanLength() >= QApplication.startDragDistance():
            self._druck = None
            ziehen_starten(self, [self.pfad], self._pm)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._druck is not None:
            self._druck = None
            self.geklickt.emit(self.pfad)
        super().mouseReleaseEvent(e)


class Bildleiste(QFrame):
    """Leiste mit allen Bildern des Modells (Eingaben + noch nicht übernommene Anhangbilder).

    Signale: ``gewaehlt(pfad)`` Klick/Pfeiltaste · ``hauptbild(pfad)`` ★ setzen · ``ansicht(pfad, schluessel)`` ·
    ``ansehen(pfad)`` groß ansehen · ``dateien(liste)`` hineingezogen · ``plus()`` „+ Bild“ angeklickt."""

    gewaehlt = Signal(str)
    hauptbild = Signal(str)
    ansicht = Signal(str, str)
    ansehen = Signal(str)
    dateien = Signal(list)
    plus = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("bildleiste")
        self.setProperty("rolle", "bildleiste")
        self.setAcceptDrops(True)
        aussen = QHBoxLayout(self)
        aussen.setContentsMargins(8, 6, 8, 6)
        aussen.setSpacing(10)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFixedHeight(KANTE + 56)
        innen = QWidget()
        innen.setObjectName("bildleiste_innen")
        self._reihe = QHBoxLayout(innen)
        self._reihe.setContentsMargins(0, 0, 0, 0)
        self._reihe.setSpacing(6)
        self._reihe.addStretch(1)
        self.scroll.setWidget(innen)
        aussen.addWidget(self.scroll, 1)
        self.b_plus = QLabel("＋\nBild\ndazu")
        self.b_plus.setObjectName("bildleiste_plus")
        self.b_plus.setProperty("rolle", "daumen_plus")
        self.b_plus.setAlignment(Qt.AlignCenter)
        self.b_plus.setFixedSize(KANTE + 10, KANTE + 40)
        self.b_plus.setCursor(Qt.PointingHandCursor)
        self.b_plus.setToolTip("Noch ein Bild dazu (z. B. eine Seitenansicht): hierher ziehen oder klicken.\n"
                               "Anhänge aus der Liste links oder der Galerie lassen sich auch hineinziehen.")
        self.b_plus.mouseReleaseEvent = lambda e: self.plus.emit() if e.button() == Qt.LeftButton else None
        self._reihe.insertWidget(0, self.b_plus)
        self.daumen: dict[str, _Daumen] = {}
        self.eintraege: list[dict] = []
        self.aktuell: str | None = None
        self.setFocusPolicy(Qt.StrongFocus)              # nach einem Klick blättern ← → weiter

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Left, Qt.Key_Right) and not e.modifiers():
            self.blaettern(-1 if e.key() == Qt.Key_Left else 1)
            return
        super().keyPressEvent(e)

    # ---------- Inhalt ----------
    def setze(self, eintraege: list[dict], aktuell: str | None):
        """eintraege: [{pfad, art: quelle|anhang, haupt, ansicht}] in Anzeige-Reihenfolge."""
        schl = [(str(e["pfad"]), e.get("art"), bool(e.get("haupt")), e.get("ansicht", "")) for e in eintraege]
        if schl != [(str(e["pfad"]), e.get("art"), bool(e.get("haupt")), e.get("ansicht", "")) for e in self.eintraege]:
            for d in self.daumen.values():
                self._reihe.removeWidget(d)
                d.deleteLater()
            self.daumen = {}
            self.eintraege = [dict(e, pfad=str(e["pfad"])) for e in eintraege]
            for i, e in enumerate(self.eintraege):
                d = _Daumen(e)
                d.geklickt.connect(self.gewaehlt)
                d.geklickt.connect(lambda _p: self.setFocus())
                d.menue.connect(self._menue)
                self._reihe.insertWidget(i, d)
                self.daumen[e["pfad"]] = d
        self.markiere(aktuell)

    def markiere(self, aktuell):
        self.aktuell = str(aktuell) if aktuell else None
        for p, d in self.daumen.items():
            d.setze_gewaehlt(p == self.aktuell)
        d = self.daumen.get(self.aktuell or "")
        if d is not None:
            self.scroll.ensureWidgetVisible(d, 30, 0)

    def pfade(self) -> list[str]:
        return [e["pfad"] for e in self.eintraege]

    def blaettern(self, schritt: int) -> str | None:
        """Nächstes/voriges Bild wählen (← →). Gibt den neuen Pfad zurück."""
        p = self.pfade()
        if not p:
            return None
        i = p.index(self.aktuell) if self.aktuell in p else (-1 if schritt > 0 else 0)
        neu = p[(i + schritt) % len(p)]
        if neu != self.aktuell:
            self.gewaehlt.emit(neu)
        return neu

    # ---------- Menü ----------
    def menue_fuer(self, pfad: str) -> QMenu:
        e = next((x for x in self.eintraege if x["pfad"] == pfad), {"art": "quelle"})
        m = QMenu(self)
        m.addAction("🖊  Im Editor zeigen", lambda: self.gewaehlt.emit(pfad))
        m.addAction("🔍  Groß ansehen", lambda: self.ansehen.emit(pfad))
        m.addSeparator()
        if e.get("haupt"):
            a = m.addAction("★  Ist das Hauptbild fürs Kneten")
            a.setEnabled(False)
        else:
            m.addAction("★  Zum Hauptbild fürs Kneten machen" + (" (übernimmt es)" if e.get("art") == "anhang" else ""),
                        lambda: self.hauptbild.emit(pfad))
        if e.get("art") != "anhang":
            sub = m.addMenu("Ansicht: " + ANSICHTEN.get(e.get("ansicht", ""), "keine Angabe"))
            for schl, name in [("", "keine Angabe"), *ANSICHTEN.items()]:
                a = sub.addAction(("✓ " if e.get("ansicht", "") == schl else "   ") + name, lambda s=schl: self.ansicht.emit(pfad, s))
        return m

    def _menue(self, pfad: str, pos: QPoint):
        self.menue_fuer(pfad).exec(pos)

    # ---------- Hineinziehen ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            eigenschaft(self, ziehen="true")

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        eigenschaft(self, ziehen="false")

    def dropEvent(self, e):
        eigenschaft(self, ziehen="false")
        pf = pfade_aus(e.mimeData())
        if pf:
            e.acceptProposedAction()
            self.dateien.emit(pf)
