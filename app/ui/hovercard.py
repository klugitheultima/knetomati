"""Gemeinsame Hover-Karte: erklärt beim Darüberfahren, was ein Knopf macht (Titel, 1–2 Sätze, ggf. Tastenkürzel).

Benutzung:  ``karte(widget, "Pinsel", "Malt Farbe ins Bild.", kuerzel="B")``
Die Karte erscheint nach kurzer Verzögerung unter dem Knopf, im Theme-Stil (dunkel, Cyan-Rand, organische Ecken).
Mit dem Schalter „Erklärungen“ (Hauptfenster) werden die Karten ausführlicher: dann kommt der Zusatztext ``mehr`` dazu.
Nur Widgets mit ``karte()`` zeigen sie; alles andere behält den (im Theme gestalteten) Standard-Tooltip.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
import atexit

from shiboken6 import delete as _qt_loeschen, isValid
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from app.theme import FARBEN
from app.ui.deko import CYAN, ORANGE, alpha, organisch

VERZOEGERUNG_MS = 350
KARTENBREITE = 290
RAND = 9                                   # Platz für das Leuchten rund um die Karte

_zustand = {"ausfuehrlich": False}
_verwalter: "_Verwalter | None" = None


def setze_ausfuehrlich(an: bool):
    """Schalter „Erklärungen“: an = Zusatztext (``mehr``) wird mit angezeigt."""
    _zustand["ausfuehrlich"] = bool(an)


def ist_ausfuehrlich() -> bool:
    return _zustand["ausfuehrlich"]


class HoverKarte(QWidget):
    """Die gestylte Karte selbst (eigenes Fenster ohne Rahmen, reagiert nicht auf die Maus)."""

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setObjectName("hovercard")
        l = QVBoxLayout(self)
        l.setContentsMargins(RAND + 14, RAND + 10, RAND + 14, RAND + 11)
        l.setSpacing(4)
        self.titel = QLabel()
        self.titel.setStyleSheet(f"background: transparent; color: {FARBEN['accent2']}; font-size: 15px; font-weight: 800;")
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"background: transparent; color: {FARBEN['text']}; font-size: 14px;")
        self.mehr = QLabel()
        self.mehr.setWordWrap(True)
        self.mehr.setStyleSheet(f"background: transparent; color: {FARBEN['dim']}; font-size: 13px;")
        self.kuerzel = QLabel()
        self.kuerzel.setStyleSheet(f"background: rgba(0,240,255,26); border: 1px solid {FARBEN['cyan']}; color: #8ff6ff; "
                                   "border-radius: 8px; padding: 2px 9px; font-size: 12px; font-weight: 700;")
        for w in (self.titel, self.text, self.mehr):
            w.setFixedWidth(KARTENBREITE)
            l.addWidget(w)
        l.addWidget(self.kuerzel, 0, Qt.AlignLeft)

    def setze(self, titel: str, text: str, kuerzel: str = "", mehr: str = ""):
        for w, t in ((self.titel, titel), (self.text, text), (self.mehr, mehr)):
            w.setText(t)
            w.setVisible(bool(t))
        self.kuerzel.setText(kuerzel)
        self.kuerzel.setVisible(bool(kuerzel))
        self.layout().activate()
        self.adjustSize()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(RAND, RAND, -RAND, -RAND)
        for i, a in ((6, 0.05), (4, 0.08), (2, 0.12)):             # weiches Cyan-Leuchten
            p.setPen(QPen(alpha(CYAN, a), i * 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawPath(organisch(r, 16, 5, 16, 5))
        pfad = organisch(r, 16, 5, 16, 5)
        p.fillPath(pfad, QColor(37, 26, 66, 250))
        p.setPen(QPen(alpha(CYAN, 0.9), 1.2))
        p.drawPath(pfad)
        p.setPen(QPen(ORANGE, 3.0, Qt.SolidLine, Qt.RoundCap))      # oranger Akzent oben links
        p.drawLine(int(r.left() + 18), int(r.top()), int(r.left() + 60), int(r.top()))


class _Verwalter(QObject):
    """Globaler Ereignisfilter: zeigt und versteckt die Karte."""

    def __init__(self):
        super().__init__(QApplication.instance())
        self.karte = HoverKarte()
        self._ziel: QWidget | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(VERZOEGERUNG_MS)
        self._timer.timeout.connect(self._zeige_ziel)

    # ---- Inhalt eines Widgets
    @staticmethod
    def _inhalt(w: QWidget):
        titel, text = w.property("hk_titel"), w.property("hk_text")
        if titel is None and text is None:
            return None
        if w.property("hk_schalter") and not ist_ausfuehrlich():
            return None                                         # nur mit eingeschaltetem „Erklärungen“
        return (str(titel or ""), str(text or ""), str(w.property("hk_kuerzel") or ""), str(w.property("hk_mehr") or ""))

    def _zeige_ziel(self):
        w = self._ziel
        if w is None or not isValid(w) or not w.isVisible() or not w.underMouse():
            return
        i = self._inhalt(w)
        if i:
            self.zeige(w, *i)

    def zeige(self, w: QWidget, titel: str, text: str, kuerzel: str = "", mehr: str = ""):
        self.karte.setze(titel, text, kuerzel, mehr if ist_ausfuehrlich() else "")
        gr = self.karte.size()
        unten = w.mapToGlobal(QPoint(0, w.height()))
        mitte = w.mapToGlobal(QPoint(w.width() // 2, 0)).x()
        x, y = mitte - gr.width() // 2, unten.y() - RAND + 4
        scr = QGuiApplication.screenAt(unten) or QGuiApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            x = max(g.left() + 4, min(x, g.right() - gr.width() - 4))
            if y + gr.height() > g.bottom():                    # kein Platz unten: über den Knopf setzen
                y = w.mapToGlobal(QPoint(0, 0)).y() - gr.height() + RAND - 4
        self.karte.move(x, y)
        self.karte.show()
        self.karte.raise_()

    def verstecke(self):
        self._timer.stop()
        self._ziel = None
        if isValid(self.karte):                                 # beim Beenden kann die Karte schon weg sein
            self.karte.hide()

    # ---- Ereignisse
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Enter and isinstance(obj, QWidget):
            if obj is not self.karte and self._inhalt(obj):
                self._ziel = obj
                self._timer.start()
            return False
        if t in (QEvent.Leave, QEvent.MouseButtonPress, QEvent.Wheel, QEvent.KeyPress, QEvent.Hide, QEvent.Close,
                 QEvent.WindowDeactivate):
            if obj is self._ziel or t in (QEvent.WindowDeactivate, QEvent.KeyPress):
                self.verstecke()
            return False
        if t == QEvent.ToolTip and isinstance(obj, QWidget):
            if self._inhalt(obj) is not None or obj.property("hk_schalter"):
                return True                                     # eigene Karte kommt über den Timer; Qt-Tooltip aus
        return False


def installieren() -> _Verwalter:
    """Liefert den (einmaligen) Verwalter; ``karte()`` hängt ihn als Ereignisfilter an das jeweilige Widget."""
    global _verwalter
    app = QApplication.instance()
    if _verwalter is None or not isValid(_verwalter) or not isValid(_verwalter.karte) or _verwalter.parent() is not app:
        _verwalter = _Verwalter()
    return _verwalter


@atexit.register
def _abbauen():
    """Die Karte ist ein Fenster ohne Eltern: vor dem Abbau der QApplication löschen (sonst Absturz beim Beenden)."""
    v = _verwalter
    if v is not None and isValid(v):
        if isValid(v.karte):
            _qt_loeschen(v.karte)
        _qt_loeschen(v)


def karte(widget: QWidget, titel: str, text: str = "", kuerzel: str = "", mehr: str = "", nur_mit_schalter: bool = False):
    """Gibt dem Widget eine Hover-Karte. ``nur_mit_schalter``: erscheint nur, wenn „Erklärungen“ eingeschaltet ist."""
    widget.setProperty("hk_titel", titel)
    widget.setProperty("hk_text", text)
    widget.setProperty("hk_kuerzel", kuerzel)
    widget.setProperty("hk_mehr", mehr)
    widget.setProperty("hk_schalter", bool(nur_mit_schalter))
    widget.setToolTip("")                                       # kein zweiter, englisch-grauer Standard-Tooltip
    widget.setAttribute(Qt.WA_Hover, True)
    widget.installEventFilter(installieren())                    # nur an Widgets mit Karte, nicht an die ganze QApplication
    return widget
