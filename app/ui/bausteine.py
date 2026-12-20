"""Kleine, wiederverwendete Oberflächenteile im Stil des Entwurfs."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from app.theme import FARBEN
from app.ui.deko import FlowLayout, Flaeche, GlowKnopf, KugelWidget, STILE, alpha, organisch
from app.ui.diktat_knopf import DiktatKnopf


def eigenschaft(w: QWidget, **props) -> QWidget:
    for k, v in props.items():
        w.setProperty(k, v)
    w.style().unpolish(w)
    w.style().polish(w)
    return w


def label(text="", rolle=None, wort=False, **props) -> QLabel:
    l = QLabel(text)
    if rolle:
        l.setProperty("rolle", rolle)
    for k, v in props.items():
        l.setProperty(k, v)
    l.setWordWrap(wort)
    l.setTextFormat(Qt.RichText if "<" in text else Qt.PlainText)
    if rolle in ("h2", "h3", "titel_gross"):                         # Überschriften: etwas weiter gesetzt
        f = QFont(l.font())
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.4 if rolle == "h3" else 0.6)
        l.setFont(f)
    return l


def h2(text) -> QLabel:
    return label(text, "h2")


def h3(text) -> QLabel:
    return label(text.upper(), "h3")


def knopf(text, rolle=None, klick=None, tip=None, checkbar=False) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("knopf_" + (rolle or "normal"))
    if rolle:
        b.setProperty("rolle", rolle)
    if klick:
        b.clicked.connect(klick)
    if tip:
        b.setToolTip(tip)
    b.setCheckable(checkbar)
    b.setCursor(Qt.PointingHandCursor)
    if rolle == "primaer":
        GlowKnopf(b)                       # orange Leuchten, Hover-Glow, Puls während Aufträge laufen
    return b


# Mindest-Innenabstand (links/oben/rechts/unten), damit Inhalt nicht in die geschwungenen Ecken läuft
_MIN_RAND = {"buehne": (11, 11, 11, 11), "karte": (16, 14, 16, 14), "spalte": (10, 10, 10, 14), "leiste": (12, 5, 14, 5), "leiste_u": (16, 6, 12, 6),
             "seite": (14, 14, 18, 18), "seiter": (18, 14, 14, 18)}


def rahmen(rolle: str, layout="v", abstand=8, rand=(0, 0, 0, 0)) -> QFrame:
    if rolle in STILE:
        f = Flaeche(rolle)
        m = _MIN_RAND.get(rolle)
        if m:
            rand = (max(rand[0], m[0]), max(rand[1], m[1]), max(rand[2], m[2]), max(rand[3], m[3]))
    else:
        f = QFrame()
    f.setProperty("rolle", rolle)
    f.setObjectName(rolle)
    l = QVBoxLayout(f) if layout == "v" else (FlowLayout(f, abstand) if layout == "fluss" else QHBoxLayout(f))
    l.setSpacing(abstand)
    l.setContentsMargins(*rand)
    return f


def karte(rand=12) -> QFrame:
    return rahmen("karte", "v", 8, (rand,) * 4)


def zeile(*teile, abstand=6, strecken=None) -> QWidget:
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 0)
    l.setSpacing(abstand)
    for t in teile:
        if t == "|":
            l.addStretch(1)
        elif isinstance(t, int):
            l.addSpacing(t)
        else:
            l.addWidget(t)
    return w


def mit_mikro(feld: QWidget) -> QWidget:
    """Textfeld + 🎤 nebeneinander (Entwurf: .withmic)."""
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 0)
    l.setSpacing(6)
    l.addWidget(feld, 1)
    l.addWidget(DiktatKnopf(feld), 0, Qt.AlignTop)
    return w


class Pille(QFrame):
    """Runde Statusanzeige mit farbigem Punkt (Entwurf: .pill)."""

    def __init__(self, text="", farbe="ok"):
        super().__init__()
        self.setProperty("rolle", "pille")
        self.setObjectName("pille")
        l = QHBoxLayout(self)
        l.setContentsMargins(10, 3, 10, 3)
        l.setSpacing(6)
        self._punkt = QLabel()
        self._punkt.setProperty("rolle", "punkt")
        self._punkt.setFixedSize(8, 8)
        self._text = QLabel(text)
        l.addWidget(self._punkt)
        l.addWidget(self._text)
        self.setze(text, farbe)

    def setze(self, text, farbe="ok"):
        self._text.setText(text)
        eigenschaft(self._punkt, farbe=farbe)


class Schalter(QAbstractButton):
    """Kleiner Ein/Aus-Schalter mit Beschriftung (Entwurf: .switch)."""

    def __init__(self, text=""):
        super().__init__()
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(42 + self.fontMetrics().horizontalAdvance(self.text()), 20)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        an = self.isChecked()
        spur = QRectF(1, 2, 32, 16)
        p.setPen(QPen(alpha(FARBEN["accent"] if an else "#4a4290", 0.9), 1))
        if an:
            g = QLinearGradient(spur.topLeft(), spur.topRight())
            g.setColorAt(0, QColor("#ff8a2a"))
            g.setColorAt(1, QColor("#ff4f9a"))
            p.setBrush(g)
        else:
            p.setBrush(QColor(FARBEN["eingabe"]))
        p.drawRoundedRect(spur, 8, 8)
        if an:                                                      # Leuchtpunkt
            p.setPen(Qt.NoPen)
            p.setBrush(alpha(FARBEN["accent"], 0.25))
            p.drawEllipse(QRectF(16, 2, 16, 16))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(FARBEN["schalter_an"] if an else FARBEN["schalter_aus"]))
        p.drawEllipse(QRectF(18 if an else 4, 5, 10, 10))
        p.setPen(QColor(FARBEN["text"]))
        p.drawText(self.rect().adjusted(40, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, self.text())


class Segment(QFrame):
    """Umschalter aus mehreren Knöpfen, genau einer aktiv (Entwurf: .seg)."""

    geaendert = Signal(int)

    def __init__(self, texte: list[str], start=0, tips: list[str] | None = None):
        super().__init__()
        self.setProperty("rolle", "segmentrahmen")
        self.setObjectName("segment")
        l = QHBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(0)
        self._gruppe = QButtonGroup(self)
        self._gruppe.setExclusive(True)
        self.knoepfe = []
        for i, t in enumerate(texte):
            b = QPushButton(t)
            b.setProperty("rolle", "segment")
            b.setProperty("lage", "erste" if i == 0 else ("letzte" if i == len(texte) - 1 else "mitte"))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            if tips and tips[i]:
                b.setToolTip(tips[i])
            self._gruppe.addButton(b, i)
            l.addWidget(b)
            self.knoepfe.append(b)
        self.knoepfe[start].setChecked(True)
        self._gruppe.idClicked.connect(self.geaendert)

    def index(self) -> int:
        return self._gruppe.checkedId()

    def setze(self, i: int):
        self.knoepfe[i].setChecked(True)

    def text(self) -> str:
        return self._gruppe.checkedButton().text()


class Optionen(QWidget):
    """Senkrechte Auswahl: je Zeile ein Knopf, genau einer aktiv. Eintrag = (Text, aktiv?, Unterzeile).

    Nicht wählbare Einträge sind ausgegraut und tragen die Unterzeile als Erklärung („kommt später …“).
    """

    geaendert = Signal(int)

    def __init__(self, eintraege: list[tuple], start=0):
        super().__init__()
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(2)
        self._gruppe = QButtonGroup(self)
        self._gruppe.setExclusive(True)
        self.knoepfe = []
        for i, (text, aktiv, unter) in enumerate(eintraege):
            b = QPushButton(text)
            b.setProperty("rolle", "option")
            b.setCheckable(True)
            b.setEnabled(aktiv)
            b.setCursor(Qt.PointingHandCursor if aktiv else Qt.ForbiddenCursor)
            self._gruppe.addButton(b, i)
            l.addWidget(b)
            self.knoepfe.append(b)
            if unter:
                u = label(unter, "unterzeile" if aktiv else "unterzeile_aus", wort=True)
                u.setContentsMargins(6, 0, 4, 4)
                l.addWidget(u)
        self.knoepfe[start].setChecked(True)
        self._gruppe.idClicked.connect(self.geaendert)

    def index(self) -> int:
        return self._gruppe.checkedId()

    def setze(self, i: int):
        if self.knoepfe[i].isEnabled():
            self.knoepfe[i].setChecked(True)


class Ablage(QFrame):
    """Fläche zum Hineinziehen von Dateien; Klick löst ``geklickt`` aus. Beim Darüberziehen läuft ein Cyan→Orange-Leuchtrand."""

    dateien = Signal(list)
    geklickt = Signal()

    def __init__(self, text: str, gross=False):
        super().__init__()
        self.setProperty("rolle", "ablage")
        self.setObjectName("ablage")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        l = QVBoxLayout(self)
        l.setContentsMargins(14, 12, 14, 12)
        self.hero = None
        if gross:
            self.hero = KugelWidget(210)
            l.addWidget(self.hero, 0, Qt.AlignHCenter)
        t = QLabel(text)
        t.setAlignment(Qt.AlignCenter)
        t.setProperty("rolle", "ablagetext" if gross else "dim")
        t.setTextFormat(Qt.RichText)
        l.addWidget(t)
        self._phase = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1600)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._schritt)

    def _schritt(self, v):
        self._phase = float(v)
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.property("ziehen") == "true":
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            pfad = organisch(QRectF(self.rect()).adjusted(3, 3, -3, -3), 28, 8, 28, 8)
            cg = QConicalGradient(QRectF(self.rect()).center(), self._phase * 360)
            cg.setColorAt(0, QColor(FARBEN["cyan"]))
            cg.setColorAt(0.5, QColor(FARBEN["accent"]))
            cg.setColorAt(1, QColor(FARBEN["cyan"]))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QBrush(cg), 11))
            p.setOpacity(0.18)
            p.drawPath(pfad)
            p.setOpacity(1)
            p.setPen(QPen(QBrush(cg), 3))
            p.drawPath(pfad)
            p.end()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            eigenschaft(self, ziehen="true")
            self._anim.start()

    def dragLeaveEvent(self, e):
        self._anim.stop()
        eigenschaft(self, ziehen="false")

    def dropEvent(self, e):
        self._anim.stop()
        eigenschaft(self, ziehen="false")
        pfade = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if pfade:
            self.dateien.emit(pfade)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.geklickt.emit()


def textfeld(text="", hoehe=90, platzhalter="") -> QPlainTextEdit:
    t = QPlainTextEdit(text)
    t.setPlaceholderText(platzhalter)
    t.setFixedHeight(hoehe)
    return t
